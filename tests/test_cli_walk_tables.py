"""The walk that finds `--json` and `--debug` keeps its own list of each subcommand's options
that take a value, because it must run when a subcommand's package could not be loaded. These
tests hold that list to the subcommands' own tables."""

from __future__ import annotations

from poisson_graph import _cli_document
from poisson_graph.downstream import _command as downstream_command
from poisson_graph.git import _command as deploy_command


def test_the_walk_s_valued_options_of_deploy_are_the_parser_s() -> None:
    valued = {
        option
        for action in deploy_command._parser()._actions
        if action.nargs != 0
        for option in action.option_strings
    }
    assert valued == _cli_document.VALUED["deploy"]


def test_the_walk_s_valued_options_of_downstream_are_the_command_s() -> None:
    assert set(downstream_command._VALUED) == _cli_document.VALUED["downstream"]


def test_the_walk_has_a_table_for_each_subcommand_and_no_other() -> None:
    assert set(_cli_document.VALUED) == set(_cli_document.VERBS) == set(_cli_document.SCHEMAS)
