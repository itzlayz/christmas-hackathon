import argparse
import subprocess
import sys

from pathlib import Path

import libcst as cst
from libcst.metadata import MetadataWrapper, PositionProvider


class SpacingFormatter(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    CONTROL_FLOW = (
        cst.If,
        cst.For,
        cst.While,
        cst.Try,
        cst.TryStar,
    )

    ASSIGNMENTS = (
        cst.Assign,
        cst.AnnAssign,
        cst.AugAssign,
    )

    def _is_multiline_assignment(self, node: cst.BaseStatement) -> bool:
        if not isinstance(node, cst.SimpleStatementLine):
            return False

        if not any(isinstance(s, self.ASSIGNMENTS) for s in node.body):
            return False

        position = self.get_metadata(PositionProvider, node)

        return position.start.line != position.end.line

    @staticmethod
    def _is_return(node: cst.BaseStatement) -> bool:
        return (
            isinstance(node, cst.SimpleStatementLine)
            and len(node.body) == 1
            and isinstance(node.body[0], cst.Return)
        )

    @staticmethod
    def _add_blank_line(
        node: cst.BaseStatement,
    ) -> cst.BaseStatement:
        lines = node.leading_lines

        if lines and lines[0].comment is None:
            return node

        return node.with_changes(leading_lines=(cst.EmptyLine(indent=False), *lines))

    def leave_IndentedBlock(
        self,
        original_node: cst.IndentedBlock,
        updated_node: cst.IndentedBlock,
    ) -> cst.IndentedBlock:
        body = list(updated_node.body)
        original = original_node.body

        for i in range(1, len(body)):
            previous = original[i - 1]
            current = original[i]

            needs_spacing = (
                isinstance(current, self.CONTROL_FLOW)
                or isinstance(previous, self.CONTROL_FLOW)
                or self._is_multiline_assignment(current)
                or self._is_multiline_assignment(previous)
            )

            if needs_spacing:
                body[i] = self._add_blank_line(body[i])

        return updated_node.with_changes(body=body)

    def leave_FunctionDef(
        self,
        original_node: cst.FunctionDef,
        updated_node: cst.FunctionDef,
    ) -> cst.FunctionDef:
        if not isinstance(updated_node.body, cst.IndentedBlock):
            return updated_node

        body = list(updated_node.body.body)

        if len(body) > 1 and self._is_return(body[-1]):
            body[-1] = self._add_blank_line(body[-1])

        return updated_node.with_changes(body=updated_node.body.with_changes(body=body))


def format_source(source: bytes, path: Path) -> bytes:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "black",
            "--quiet",
            "--stdin-filename",
            str(path.resolve()),
            "-",
        ],
        input=source,
        capture_output=True,
        check=True,
    )

    formatted = result.stdout

    if not formatted:
        return source

    module = cst.parse_module(formatted)

    if b"# fmt:" in formatted:
        return formatted

    wrapper = MetadataWrapper(module)
    result = wrapper.visit(SpacingFormatter())

    return result.bytes


def main() -> int:
    parser = argparse.ArgumentParser()

    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--check", action="store_true")

    args = parser.parse_args()

    changed = False
    failed = False

    for path in args.files:
        try:
            original = path.read_bytes()
            formatted = format_source(original, path)

            if original == formatted:
                continue

            changed = True

            if args.check:
                print(f"would reformat: {path}")
                continue

            path.write_bytes(formatted)
            print(f"reformatted: {path}")

        except Exception as error:
            failed = True
            print(f"{path}: {error}", file=sys.stderr)

            if isinstance(error, subprocess.CalledProcessError):
                print(
                    error.stderr.decode(errors="replace"),
                    file=sys.stderr,
                )

    if failed:
        return 2

    return int(args.check and changed)


if __name__ == "__main__":
    sys.exit(main())
