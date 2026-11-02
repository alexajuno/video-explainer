"""The one place that talks to a language model: the `claude` CLI, on the user's Claude login.

Callers use `ClaudeCodeLLM.ask` and get data that fits their JSON Schema, with the tokens and cost
of the call. `make_llm` reads the environment:

    EXPLAINER_MODEL    the model, opus by default
    EXPLAINER_EFFORT   --effort, low by default (see the README for why)
    EXPLAINER_TIMEOUT  seconds for one call, 300 by default
"""

import asyncio
import json
import os
import subprocess
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

import jsonschema

CLAUDE_MODEL = "opus"
TIMEOUT = 300  # seconds for one call: an outline of a long document takes a while


class ErrorKind(StrEnum):
    timeout = "timeout"
    bad_output = "bad_output"  # the reply is not JSON, or does not fit the schema
    provider = "provider"  # login, rate limit, the CLI is missing, a non-zero exit


@dataclass
class Usage:
    """What one call used, as the CLI reports it.

    input_tokens is only the input that did not come from or go into the cache. The harness's own
    prompt shows in cache_creation_input_tokens on a first call and in
    cache_read_input_tokens after. cost_usd is the CLI's total_cost_usd, at list price (the CLI
    says costBasis "list"), so it is not what a subscription is charged.

    seconds is the wall time of the whole call, including starting the CLI.
    """

    model: str  # the model that answered, as the provider names it
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    seconds: float
    cache_creation_input_tokens: int | None = None
    cache_read_input_tokens: int | None = None


@dataclass
class Reply:
    data: dict  # fits the schema that was asked
    usage: Usage


class LLMError(Exception):
    def __init__(self, kind: ErrorKind, message: str, usage: Usage | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        # What a failed call still used; None when the provider reported nothing.
        self.usage = usage


class LLM(Protocol):
    async def ask(self, system: str, prompt: str, schema: dict) -> Reply:
        """Returns data that fits `schema`, or raises LLMError."""
        ...


def check(data: Any, schema: dict, usage: Usage) -> dict:
    # A broken schema raises jsonschema.SchemaError: that is a bug of the caller, not a bad reply.
    try:
        jsonschema.validate(data, schema)
    except jsonschema.ValidationError as error:
        message = f"the reply does not fit the schema at {error.json_path}: {error.message}"
        raise LLMError(ErrorKind.bad_output, message, usage) from error
    return data


def describe(error: Exception) -> str:
    return f"{type(error).__name__}: {str(error)[:300]}"


# Takes the command and its stdin text, returns what the process printed.
Runner = Callable[[list[str], str], Awaitable[subprocess.CompletedProcess[str]]]


async def run_command(command: list[str], stdin: str) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp:  # an empty folder, so no project files are in reach
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=tmp,
        )
        try:
            stdout, stderr = await process.communicate(stdin.encode())
        except asyncio.CancelledError:
            process.kill()  # a call that timed out must not leave claude running
            await process.wait()
            raise
    return subprocess.CompletedProcess(
        command, process.returncode, stdout.decode(), stderr.decode()
    )


def claude_usage(output: dict, model: str, seconds: float) -> Usage | None:
    try:
        tokens = output["usage"]
        return Usage(
            model=next(iter(output["modelUsage"]), model),
            input_tokens=tokens["input_tokens"],
            output_tokens=tokens["output_tokens"],
            cost_usd=output["total_cost_usd"],
            seconds=seconds,
            cache_creation_input_tokens=tokens["cache_creation_input_tokens"],
            cache_read_input_tokens=tokens["cache_read_input_tokens"],
        )
    except (KeyError, TypeError):  # a CLI that changed its output must not be read as zero tokens
        return None


def read_claude_reply(
    done: subprocess.CompletedProcess[str], schema: dict, model: str, seconds: float
) -> Reply:
    try:
        output = json.loads(done.stdout)
    except json.JSONDecodeError:
        output = None
    usage = claude_usage(output, model, seconds) if isinstance(output, dict) else None
    # A failed call exits 1 and prints a JSON with is_error true on stdout, whose `result` says why.
    if isinstance(output, dict) and output.get("is_error"):
        raise LLMError(ErrorKind.provider, f"claude failed: {output.get('result')}", usage)
    if done.returncode != 0:
        tail = "\n".join(done.stderr.splitlines()[-5:])
        raise LLMError(ErrorKind.provider, f"claude exited with {done.returncode}: {tail}", usage)
    if not isinstance(output, dict):
        raise LLMError(ErrorKind.bad_output, f"claude printed no JSON: {done.stdout[:200]!r}")
    if usage is None:
        raise LLMError(ErrorKind.provider, "claude's JSON has no usage numbers")

    # A model that cannot meet the schema ends with exit 0, structured_output null, prose in result.
    if output.get("structured_output") is None:
        said = str(output.get("result"))[:200]
        raise LLMError(ErrorKind.bad_output, f"claude gave no structured reply: {said}", usage)
    return Reply(check(output["structured_output"], schema, usage), usage)


class ClaudeCodeLLM:
    """Runs the `claude` CLI, which is logged in with the user's Claude subscription."""

    def __init__(
        self,
        model: str = CLAUDE_MODEL,
        timeout: float = TIMEOUT,
        run: Runner = run_command,
        effort: str | None = None,  # low, medium, high, xhigh or max; None leaves the CLI's own
    ) -> None:
        self.model = model
        self.timeout = timeout
        self.run = run
        self.effort = effort

    async def ask(self, system: str, prompt: str, schema: dict) -> Reply:
        command = [
            "claude",
            "-p",  # the prompt goes on stdin: a long one would not fit in an argument
            "--safe-mode",  # no CLAUDE.md, hooks, plugins or MCP servers; --bare skips the login
            "--tools",
            "",  # no tools: the model cannot touch files, and no tool definitions are sent
            "--permission-mode",
            "dontAsk",  # --safe-mode keeps the user's defaultMode, which can be bypassPermissions
            "--no-session-persistence",
            "--output-format",
            "json",
            "--model",
            self.model,
            "--system-prompt",
            system,
            "--json-schema",
            json.dumps(schema),
        ]
        if self.effort:
            command += ["--effort", self.effort]
        started = time.monotonic()
        try:
            async with asyncio.timeout(self.timeout):
                done = await self.run(command, prompt)
        except TimeoutError:
            raise LLMError(
                ErrorKind.timeout, f"claude gave no answer in {self.timeout} s"
            ) from None
        except OSError as error:  # FileNotFoundError when claude is not installed
            raise LLMError(ErrorKind.provider, f"claude could not be started: {error}") from error
        return read_claude_reply(done, schema, self.model, time.monotonic() - started)


def make_llm() -> ClaudeCodeLLM:
    return ClaudeCodeLLM(
        os.environ.get("EXPLAINER_MODEL", CLAUDE_MODEL),
        float(os.environ.get("EXPLAINER_TIMEOUT", TIMEOUT)),
        effort=os.environ.get("EXPLAINER_EFFORT", "low") or None,
    )
