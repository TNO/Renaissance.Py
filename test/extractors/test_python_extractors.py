# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the Python AST codebase extractor."""

from pathlib import Path

from hamcrest import assert_that, empty, is_not, not_none

import targets
from renaissance.integrations.python.ast.extractor import PythonExtractor


class TestPythonExtractor:
    """AI: Tests for the Python AST codebase extractor."""

    def test_extractor(self) -> None:
        """AI: Verify PythonExtractor can be instantiated."""
        extractor = PythonExtractor()
        assert_that(extractor, not_none())
        # TODO(pjljvandelaar): Wrong test - A constructor never returns None
        #  https://github.com/TNO/Renaissance.Py/issues/438

    def test_extract_python_file(self) -> None:
        """AI: Verify processing a Python file populates the extractor's codebase and graph."""
        extractor = PythonExtractor()
        extractor.process(Path(targets.__file__).parent / "demo.py")

        assert_that(extractor.codebase, is_not(empty()))
        assert_that(extractor.graph, not_none())
        assert_that(extractor.graph.nodes, is_not(empty()))
        assert_that(extractor.graph.edges, is_not(empty()))

    def test_extract_python_file_and_save_graphml(self) -> None:
        """AI: Verify processing a Python file and saving its graph produces a readable graphml file."""
        extractor = PythonExtractor()
        extractor.process(Path(targets.__file__).parent / "demo.py")
        graphml = Path(targets.__file__).parent / "demo.graphml"
        extractor.save_graph(graphml)
        try:
            with graphml.open() as f:
                content = f.readlines()
                assert_that(content, is_not(empty()), "demo.graphml")
        finally:
            if graphml.exists():
                graphml.unlink()
