# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Adapter that parses source code with tree-sitter into the internal LST representation."""

lazy from tree_sitter import Language, Parser

from renaissance.core.pattern import detect_placeholder, replace_dollar
from renaissance.parser_bindings.tree_sitter.lst import LST, LSTNode


class TreeSitterAdapter:
    """AI: Adapter that parses source code with tree-sitter into the internal LST representation."""

    def __init__(self, grammar_module) -> None:
        """AI: Configure a tree-sitter parser for the given language grammar."""
        language = Language(grammar_module.language())
        self.language = language
        self.parser = Parser(language)

    def parse_code(self, source_code: str):
        """AI: Parse source_code with tree-sitter and return the resulting parse tree."""
        return self.parser.parse(bytes(source_code, "utf8"))

    def to_lst(self, source_code: str, tree) -> LST:
        """AI: Convert a tree-sitter parse tree of source_code into an LST."""
        root_node = tree.root_node
        source_code = replace_dollar(source_code)
        return LST(self._convert_node(root_node, source_code, None))

    def _convert_node(self, node, source_code: str, parent, root=None) -> LSTNode:
        signature = source_code[node.start_byte : node.end_byte]
        is_ph, coerced_type, ph_name = detect_placeholder(signature, node.type)

        lst_node = LSTNode(
            node_type=coerced_type if is_ph else node.type,
            properties={
                "start_point": node.start_point,
                "end_point": node.end_point,
                "source_code": source_code,
                "name": ph_name,
                "is_named": node.is_named,
                **(
                    {
                        "placeholder": True,
                        "placeholder_name": ph_name,
                        "original_node_type": node.type,
                    }
                    if is_ph
                    else {}
                ),
            },
            signature=signature,
            offset=node.start_byte,
            children=[],
            parent=parent,
            root=root,
        )
        if not root:
            root = lst_node

        for child in node.children:
            lst_child = self._convert_node(child, source_code, lst_node, root)
            lst_node.add_child(lst_child)
        return lst_node
