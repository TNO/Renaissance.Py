# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Process multiple ASTs in parallel by applying a shared action to each."""

import concurrent.futures
import re
from collections.abc import Callable, Iterable, Sequence
from functools import partial
from typing import Any

from renaissance.syntax_tree.ast_factory import ASTFactory
from renaissance.syntax_tree.ast_node import ASTNode
from renaissance.syntax_tree.ast_processor import ASTProcessor

AST_FACTORY_AND_ATU = tuple[ASTFactory, ASTNode]
Action = Callable[[ASTProcessor], Callable[[], Any] | None]
IterableProvider = Callable[[], Iterable[AST_FACTORY_AND_ATU]]


class BatchASTProcessor:
    """AI: Process multiple ASTs in parallel by applying a shared action to each."""

    def __init__(self, in_memory: bool = False, max_processes: int = 4) -> None:
        """Initialize the BatchASTProcessor.

        Args:
            in_memory (bool): Flag to indicate if processing should be done in memory. Defaults to False.
            max_processes (int): The maximum number of processes to use. Defaults to 4.

        """
        self.in_memory: bool = in_memory
        self.in_memory_files: dict[str, str] = {}
        self.max_processes = max_processes

    def once(
        self,
        iterable: Iterable[AST_FACTORY_AND_ATU] | IterableProvider,
        actions: Action | Sequence[Action],
        file_filter: str | re.Pattern[str] | None = None,
    ) -> None:
        """Process a given iterable of ATU objects or an IterableProvider with specified actions.

        Args:
            iterable (Iterable[ATU] | IterableProvider): The iterable or provider of ATU objects to process.
            actions (Action | Sequence[Action]): The action or sequence of actions to apply to each item in the iterable.
            file_filter (Optional[str | re.Pattern], optional): A filter to apply to file names. Defaults to None.

        """
        iterable = iterable() if callable(iterable) else iterable
        self.__process(iterable, actions, self.in_memory, file_filter)

    def repeat(
        self,
        iterable_provider: IterableProvider,
        actions: Action | Sequence[Action],
        file_filter: str | re.Pattern[str] | None = None,
        max_repeat: int = 5,
    ) -> None:
        """Repeats the processing of items provided by the iterableProvider until no changes left.

        Up to a maximum number of times.

        Args:
            iterable_provider (IterableProvider): A provider that yields items to be processed.
            actions (Action | Sequence[Action]): A single action or a sequence of actions to be performed on each item.
            file_filter (Optional[str | re.Pattern], optional): A filter to apply to the files being processed. Defaults to None.
            max_repeat (int, optional): The maximum number of times to repeat the processing. Defaults to 5.

        """
        self.__process(iterable_provider(), actions, self.in_memory, file_filter, max_repeat)

    def __process(
        self,
        iterable: Iterable[tuple[ASTFactory, ASTNode]],
        actions: Action | Sequence[Action],
        in_memory: bool = False,
        file_filter: str | re.Pattern[str] | None = None,
        max_repeat: int = 1,
    ) -> None:
        filter_pattern = (
            file_filter if isinstance(file_filter, re.Pattern) else re.compile(file_filter) if file_filter is not None else None
        )

        def is_eligible(item: tuple[ASTFactory, ASTNode]) -> bool:
            return BatchASTProcessor.__eligible_file(filter_pattern, item)

        actions = actions if isinstance(actions, Sequence) else [actions]
        # use parallel processing possible here
        partial_process_item = partial(
            process_atu,
            self=self,
            actions=actions,
            in_memory=in_memory,
            max_repeat=max_repeat,
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_processes) as executor:
            for results in executor.map(partial_process_item, filter(is_eligible, iterable)):
                for my_callable in results:
                    # the post-processing is done in the main thread
                    my_callable()

    def _replace_if_in_memory(self, item: AST_FACTORY_AND_ATU) -> AST_FACTORY_AND_ATU:
        if self.in_memory and self.in_memory_files.get(item[1].filename):
            return item[0], item[0].create_from_text(
                self.in_memory_files[item[1].filename],
                item[1].filename,
            )
        return item

    @staticmethod
    def __eligible_file(file_filter: re.Pattern[str] | None, item: AST_FACTORY_AND_ATU) -> bool:
        return file_filter is None or file_filter.prefixmatch(item[1].filename) is not None


def process_atu(
    atu: AST_FACTORY_AND_ATU,
    self: BatchASTProcessor,
    actions: Sequence[Action],
    in_memory: bool,
    max_repeat: int,
) -> Sequence[Callable[[], None]]:
    """AI: Run the given actions against one ATU, repeating up to max_repeat times, and return deferred result callables."""
    atu = self._replace_if_in_memory(atu)
    ast_processor = ASTProcessor(atu[1], atu[0], in_memory)
    results: list[Callable[[], None]] = []

    for repeat in range(max_repeat):
        for action in actions:
            ast_processor.repeat_step = repeat
            result = action(ast_processor)
            if result:
                results.append(result)
        has_changed = ast_processor.has_changed()
        if not has_changed:
            return results
        ast_processor = ast_processor.commit()
        if self.in_memory:
            self.in_memory_files[ast_processor.filename] = ast_processor.apply_to_string()
    return results
