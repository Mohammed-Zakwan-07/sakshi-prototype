import asyncio
import json
import shutil
import subprocess
import time
from typing import List
import httpx

from config import Settings
from schemas.interview import AssessmentQuestion, CodeExecutionResult, TestCaseResult


def _build_python_harness(code: str, question: AssessmentQuestion) -> str:
    """Build a self-contained Python test runner script that emits JSON results to stdout."""
    tests_payload = [tc.model_dump() for tc in question.test_cases]
    fn_name = question.function_name or ""
    harness = f"""
import io, json, sys, time, traceback, contextlib

CANDIDATE_CODE = {json.dumps(code)}
TESTS = {json.dumps(tests_payload)}
FN_NAME = {json.dumps(fn_name)}

namespace = {{}}
results = []

try:
    compiled = compile(CANDIDATE_CODE, "<candidate_solution>", "exec")
    exec(compiled, namespace)
except Exception as exc:
    print(json.dumps({{
        "compile_error": traceback.format_exc(),
        "results": []
    }}))
    sys.exit(0)

target_fn = namespace.get(FN_NAME) if FN_NAME else None
if target_fn is None and not FN_NAME:
    callables = [v for k, v in namespace.items() if callable(v) and not k.startswith("_")]
    if len(callables) == 1:
        target_fn = callables[0]

for idx, tc in enumerate(TESTS):
    t0 = time.perf_counter()
    raw_in = tc.get("input", "")
    expected_raw = tc.get("expected_output", "")
    desc = tc.get("description", f"Test {{idx + 1}}")
    try:
        if target_fn is not None:
            parsed_args = json.loads(raw_in) if raw_in.strip() else []
            if isinstance(parsed_args, list):
                actual_val = target_fn(*parsed_args)
            elif isinstance(parsed_args, dict):
                actual_val = target_fn(**parsed_args)
            else:
                actual_val = target_fn(parsed_args)
            actual_str = json.dumps(actual_val) if not isinstance(actual_val, str) else actual_val
            try:
                expected_val = json.loads(expected_raw)
                passed = actual_val == expected_val
            except Exception:
                passed = str(actual_val).strip() == str(expected_raw).strip()
        else:
            stdout_buf = io.StringIO()
            stdin_buf = io.StringIO(raw_in)
            old_stdin = sys.stdin
            sys.stdin = stdin_buf
            try:
                with contextlib.redirect_stdout(stdout_buf):
                    exec(compile(CANDIDATE_CODE, "<candidate_solution>", "exec"), {{}})
            finally:
                sys.stdin = old_stdin
            actual_str = stdout_buf.getvalue().strip()
            passed = actual_str == str(expected_raw).strip()
        results.append({{
            "test_index": idx + 1,
            "description": desc,
            "passed": bool(passed),
            "expected": str(expected_raw),
            "actual": str(actual_str),
            "error": None,
            "runtime_ms": round((time.perf_counter() - t0) * 1000, 2),
        }})
    except Exception as exc:
        results.append({{
            "test_index": idx + 1,
            "description": desc,
            "passed": False,
            "expected": str(expected_raw),
            "actual": "",
            "error": f"{{type(exc).__name__}}: {{exc}}",
            "runtime_ms": round((time.perf_counter() - t0) * 1000, 2),
        }})

print(json.dumps({{"compile_error": None, "results": results}}))
"""
    return harness.strip()


def _parse_harness_output(
    stdout: str, stderr: str, sandbox_mode: str, question: AssessmentQuestion
) -> CodeExecutionResult:
    try:
        payload = json.loads(stdout.strip().splitlines()[-1]) if stdout.strip() else {}
    except Exception:
        return CodeExecutionResult(
            execution_enabled=True,
            execution_status="error",
            sandbox_mode=sandbox_mode,
            passed_count=0,
            total_count=len(question.test_cases),
            stdout=stdout[:2000],
            stderr=stderr[:2000],
            error_message=stderr.strip() or "Sandbox returned non-JSON output.",
        )

    if payload.get("compile_error"):
        return CodeExecutionResult(
            execution_enabled=True,
            execution_status="error",
            sandbox_mode=sandbox_mode,
            passed_count=0,
            total_count=len(question.test_cases),
            stdout="",
            stderr=payload["compile_error"][:2000],
            error_message="Syntax or import error in submitted code.",
        )

    raw_results = payload.get("results", [])
    test_results: List[TestCaseResult] = []
    for item in raw_results:
        is_hidden = False
        idx = item.get("test_index", 1) - 1
        if 0 <= idx < len(question.test_cases):
            is_hidden = question.test_cases[idx].is_hidden
        test_results.append(
            TestCaseResult(
                test_index=item.get("test_index", 1),
                description=item.get("description", ""),
                passed=bool(item.get("passed", False)),
                expected="[Hidden]" if is_hidden else str(item.get("expected", "")),
                actual="[Hidden]" if is_hidden else str(item.get("actual", "")),
                error=item.get("error"),
                runtime_ms=item.get("runtime_ms"),
            )
        )

    passed_count = sum(1 for r in test_results if r.passed)
    total_count = len(test_results) or len(question.test_cases)
    status = "passed" if total_count > 0 and passed_count == total_count else "failed"
    return CodeExecutionResult(
        execution_enabled=True,
        execution_status=status,
        sandbox_mode=sandbox_mode,
        passed_count=passed_count,
        total_count=total_count,
        test_results=test_results,
        stdout=stdout[:1000],
        stderr=stderr[:1000],
    )


class CodeSandboxService:
    """Isolated code execution gateway. Never executes candidate code directly in FastAPI."""

    def __init__(self, settings: Settings):
        self.mode = (settings.code_sandbox_mode or "disabled").strip().lower()
        self.sandbox_url = (settings.code_sandbox_url or "").strip().rstrip("/")
        self.api_key = (settings.code_sandbox_api_key or "").strip()
        self.timeout_seconds = settings.code_sandbox_timeout_seconds
        self.memory_mb = settings.code_sandbox_memory_mb

    async def execute_python(
        self, code: str, question: AssessmentQuestion
    ) -> CodeExecutionResult:
        if self.mode == "disabled":
            return CodeExecutionResult(
                execution_enabled=False,
                execution_status="sandbox_unavailable",
                sandbox_mode="disabled",
                passed_count=0,
                total_count=len(question.test_cases),
                error_message=(
                    "Live code execution is disabled because no isolated sandbox is configured "
                    "(CODE_SANDBOX_MODE=disabled). Submit your code for static review, or configure "
                    "an isolated HTTP/Docker sandbox in backend/.env."
                ),
            )

        harness_script = _build_python_harness(code, question)

        if self.mode == "http":
            if not self.sandbox_url:
                return CodeExecutionResult(
                    execution_enabled=False,
                    execution_status="sandbox_unavailable",
                    sandbox_mode="http",
                    passed_count=0,
                    total_count=len(question.test_cases),
                    error_message="CODE_SANDBOX_MODE=http requires CODE_SANDBOX_URL in backend/.env.",
                )
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            payload = {
                "language": "python",
                "version": "3.12.0",
                "files": [{"name": "runner.py", "content": harness_script}],
                "run_timeout": int(self.timeout_seconds * 1000),
                "run_memory_limit": self.memory_mb * 1024 * 1024,
            }
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds + 5.0) as client:
                    resp = await client.post(self.sandbox_url, json=payload, headers=headers)
                if resp.status_code >= 400:
                    return CodeExecutionResult(
                        execution_enabled=False,
                        execution_status="sandbox_unavailable",
                        sandbox_mode="http",
                        total_count=len(question.test_cases),
                        error_message=f"Isolated sandbox returned HTTP {resp.status_code}.",
                    )
                data = resp.json()
                compile_block = data.get("compile") or {}
                if compile_block and compile_block.get("code", 0) != 0:
                    return CodeExecutionResult(
                        execution_enabled=True,
                        execution_status="error",
                        sandbox_mode="http",
                        total_count=len(question.test_cases),
                        stderr=(compile_block.get("stderr") or compile_block.get("output") or "")[:2000],
                        error_message="Compilation or syntax error in sandbox.",
                    )
                run_block = data.get("run", data)
                stdout = run_block.get("stdout", "")
                stderr = run_block.get("stderr", "")
                if run_block.get("signal") == "SIGKILL" or "timeout" in str(run_block.get("status", "")).lower():
                    return CodeExecutionResult(
                        execution_enabled=True,
                        execution_status="timeout",
                        sandbox_mode="http",
                        total_count=len(question.test_cases),
                        stderr=stderr[:1000],
                        error_message=f"Execution exceeded {self.timeout_seconds}s time limit.",
                    )
                return _parse_harness_output(stdout, stderr, "http", question)
            except httpx.TimeoutException:
                return CodeExecutionResult(
                    execution_enabled=True,
                    execution_status="timeout",
                    sandbox_mode="http",
                    total_count=len(question.test_cases),
                    error_message=f"Code execution timed out after {self.timeout_seconds}s.",
                )
            except httpx.RequestError as exc:
                return CodeExecutionResult(
                    execution_enabled=False,
                    execution_status="sandbox_unavailable",
                    sandbox_mode="http",
                    total_count=len(question.test_cases),
                    error_message=f"Isolated sandbox service unreachable: {exc}",
                )

        if self.mode == "docker":
            docker_bin = shutil.which("docker")
            if not docker_bin:
                return CodeExecutionResult(
                    execution_enabled=False,
                    execution_status="sandbox_unavailable",
                    sandbox_mode="docker",
                    total_count=len(question.test_cases),
                    error_message="CODE_SANDBOX_MODE=docker is set, but Docker CLI is not installed.",
                )
            cmd = [
                docker_bin,
                "run",
                "--rm",
                "-i",
                "--network=none",
                f"--memory={self.memory_mb}m",
                "--cpus=0.5",
                "--pids-limit=32",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,size=16m",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--user=65534:65534",
                "python:3.12-slim",
                "python",
                "-I",
                "-",
            ]
            t0 = time.perf_counter()
            try:
                proc = await asyncio.to_thread(
                    subprocess.run,
                    cmd,
                    input=harness_script,
                    text=True,
                    capture_output=True,
                    timeout=self.timeout_seconds + 2.0,
                )
                stderr_lower = (proc.stderr or "").lower()
                if proc.returncode != 0 and any(
                    marker in stderr_lower
                    for marker in (
                        "cannot connect to the docker",
                        "failed to connect to the docker",
                        "dockerdesktoplinuxengine",
                        "is the docker daemon running",
                    )
                ):
                    return CodeExecutionResult(
                        execution_enabled=False,
                        execution_status="sandbox_unavailable",
                        sandbox_mode="docker",
                        total_count=len(question.test_cases),
                        error_message="Docker daemon is not running; start Docker Desktop to enable isolated Python execution.",
                    )
                if proc.returncode != 0 and "unable to find image" in stderr_lower:
                    return CodeExecutionResult(
                        execution_enabled=False,
                        execution_status="sandbox_unavailable",
                        sandbox_mode="docker",
                        total_count=len(question.test_cases),
                        error_message="Docker image 'python:3.12-slim' is not available locally. Run: docker pull python:3.12-slim",
                    )
                return _parse_harness_output(proc.stdout, proc.stderr, "docker", question)
            except FileNotFoundError:
                return CodeExecutionResult(
                    execution_enabled=False,
                    execution_status="sandbox_unavailable",
                    sandbox_mode="docker",
                    total_count=len(question.test_cases),
                    error_message="Docker CLI executable not found; isolated sandbox unavailable.",
                )
            except subprocess.TimeoutExpired:
                return CodeExecutionResult(
                    execution_enabled=True,
                    execution_status="timeout",
                    sandbox_mode="docker",
                    total_count=len(question.test_cases),
                    error_message=f"Container execution timed out after {self.timeout_seconds}s (elapsed {time.perf_counter()-t0:.1f}s).",
                )

        return CodeExecutionResult(
            execution_enabled=False,
            execution_status="sandbox_unavailable",
            sandbox_mode=self.mode,
            total_count=len(question.test_cases),
            error_message=f"Unsupported CODE_SANDBOX_MODE '{self.mode}'. Execution disabled.",
        )
