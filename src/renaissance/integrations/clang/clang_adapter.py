# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Adapter that parses C/C++ source with libclang into the internal LST representation."""

lazy from clang import cindex

from renaissance.integrations.tree_sitter.lst import LST, LSTNode
from renaissance.utils.ast_utils import detect_placeholder


class ClangAdapter:
    """AI: Adapter that parses C/C++ source with libclang into the internal LST representation."""

    def __init__(self, clang_path: str | None = None, args: list | None = None) -> None:
        """AI: Configure the libclang native library location and default parse arguments."""
        if clang_path and cindex.Config.library_path is None:
            cindex.Config.set_library_path(clang_path)
        self.args = args or ["-std=c++17"]

    def parse(self, file_path: str) -> LST:
        """AI: Parse the C/C++ source file at file_path into an LST."""
        index = cindex.Index.create()
        translation_unit = index.parse(file_path, args=self.args)
        return LST(self._convert_node(translation_unit.cursor))

    def load_from_text(self, text: str, file_name: str):
        """AI: Parse in-memory C/C++ source text as the given file_name into an LST."""
        index = cindex.Index.create()
        translation_unit = index.parse(file_name, unsaved_files=[(file_name, text)], args=[])
        return LST(self._convert_node(translation_unit.cursor))

    def to_lst(self, source_code: str) -> LST:
        """AI: Parse a C/C++ source code string into an LST."""
        # source_code= replace_dollar(source_code)
        return self.load_from_text(source_code, "no_src.cpp")

    def _convert_node(self, cursor: cindex.Cursor, parent: LSTNode | None = None) -> LSTNode:
        try:
            kind = cursor.kind.name
        except Exception as e:
            print(e.__cause__)
            kind = "invalid kind"
        signature = cursor.spelling or cursor.displayname or kind

        is_ph, coerced_type, ph_name = detect_placeholder(signature, kind)

        node = LSTNode(
            node_type=coerced_type if is_ph else kind,
            properties={
                "spelling": cursor.spelling,
                "type": str(cursor.type.spelling),
                "location": str(cursor.location),
                "is_definition": cursor.is_definition(),
                "name": ph_name,
                **(
                    {
                        "placeholder": True,
                        "placeholder_name": ph_name,
                        "original_node_type": cursor.kind.name,
                    }
                    if is_ph
                    else {}
                ),
            },
            signature=signature,
            offset=cursor.extent.start.offset,
            parent=parent,
        )

        for child in cursor.get_children():
            child_node = self._convert_node(child, parent=node)
            node.add_child(child_node)
        return node
