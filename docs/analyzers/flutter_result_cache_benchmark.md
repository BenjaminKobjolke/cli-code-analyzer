# Flutter result-cache benchmark follow-up

## Result

The PMD-ready full-rules benchmark completed all three independent populations and all six repeats as genuine CLI result-cache hits. The three populations covered the same frozen 71-target Flutter workload, completed both PMD rules and Semgrep without tool failures, and wrote a result database. Each repeat printed `Using cached results (no fresh analysis)` and had a valid timing trace with zero Flutter commands.

The run-owned temporary directory caused Semgrep 1.173.0's `semgrep-core` to exit 2 on Windows with `Unix_error: The data area passed to a system call is too small. socketpair`. Re-running the direct scan with the inherited `TEMP` and `TMP` scanned all 71 targets successfully. The analyzer-only confirmation and every population and repeat then used those inherited temporary paths; the rest of the benchmark environment stayed fixed.

## Samples

| Series | Sample | Role | Outer seconds | CLI seconds | Flutter seconds | Cache hit | Exit / tool failures |
| ---: | ---: | --- | ---: | ---: | ---: | --- | --- |
| 1 | 1 | Population | 53.324 | 53.020 | 39.527 | No | CLI 0 / 0 |
| 1 | 2 | Hit | 1.104 | 0.815 | — | Yes | CLI 0 / 0 |
| 1 | 3 | Hit | 1.156 | 0.869 | — | Yes | CLI 0 / 0 |
| 2 | 1 | Population | 47.815 | 47.539 | 34.260 | No | CLI 0 / 0 |
| 2 | 2 | Hit | 1.252 | 0.982 | — | Yes | CLI 0 / 0 |
| 2 | 3 | Hit | 1.240 | 0.979 | — | Yes | CLI 0 / 0 |
| 3 | 1 | Population | 49.294 | 49.006 | 35.717 | No | CLI 0 / 0 |
| 3 | 2 | Hit | 1.457 | 1.062 | — | Yes | CLI 0 / 0 |
| 3 | 3 | Hit | 1.407 | 1.035 | — | Yes | CLI 0 / 0 |

Population outer median was 49.294 s (47.815–53.324); hit outer median was 1.246 s (1.104–1.457). Population CLI median was 49.006 s (47.539–53.020); hit CLI median was 0.981 s (0.815–1.062). These samples show an observed median CLI saving of 48.026 s. Outer durations use output capture file creation-to-close timestamps; CLI durations are from the existing probe and Flutter durations are from its subprocess trace.

Each population ran one Flutter command over 71 targets and returned Flutter exit 1 for ordinary findings; the configured CLI finding policy returned exit 0. Each population's 11 normalized Flutter diagnostics matched the others. All six hits had the exact hit message and no Flutter command. The machine-readable artifact contains the full diagnostic records, all sample data, the five earlier failed attempts as history, and timing summaries. Machine-specific traces and raw logs remain in the ignored `tickets/21582/measure/` folder.

## Inputs and limits

The scratch app was checked out at `ea08be4e2465cb61dc2c98583ffb0db4bd200a38`. All 71 target hashes matched the frozen manifest. The `pubspec.lock` SHA-256 was `06d83bd7d56305f409c79d0073f3f975619bb4d9460551aae2658fe7d2512f67`; the rules SHA-256 was `c0c4e8b52a7887f7dc31f89b912dc2260e4a144f58be9f61783dbeb36ef68706`. Tool versions were Flutter 3.47.4 / Dart 3.13.3, Python 3.14.0, FVM 4.0.5, PMD 7.17.0 / Java 17.0.2 and Semgrep 1.173.0. The installed PMD bin directory was added only to benchmark child `PATH`.

Run-owned FVM, Pub and analyzer state stayed stable across all nine samples. The three series used separate fresh result-output directories; each directory was reused for its own population and two repeats. `TEMP` and `TMP` used their inherited values after the direct failure diagnosis. These are not cold Flutter or operating-system measurements. No analyzer code, rules or dependencies were changed.

## Replay

From the frozen scratch app root, add the existing PMD bin directory before the inherited `PATH`, set `CLI_ANALYZER_CHANGED_SINCE=e88a1901b7cc127837f0a05198c609b4ae1cb5e7`, `PYTHONHASHSEED=0`, and point `FVM_CACHE_PATH`, `PUB_CACHE` and `ANALYZER_STATE_LOCATION_OVERRIDE` to stable run-owned directories. Keep inherited `TEMP` and `TMP`; do not replace them with a run-owned temp directory on this Windows setup. Use the existing analyzer Python, `tools/measure_flutter_analysis.py`, `main.py`, and `code_analysis_rules.json`.

For each independent series, make a new empty output folder. Run the existing probe command once to populate it, verify the CLI JSON has no tool failures and the result database exists, then run it twice more against the same folder with new trace paths:

```powershell
& $analyzerPython $benchmarkProbe $analyzerMain $sampleTrace --language flutter --path . --only-changed --rules code_analysis_rules.json --output $seriesOutput --format json
```

Count a hit only when stderr contains the exact message `Using cached results (no fresh analysis)` and the trace contains zero Flutter commands. Do not mix these CLI result-cache hits with warm Flutter executions.

## Historical failed attempts

The five attempts before the corrected environment diagnosis remain in the artifact. Three original attempts, one retry after a scheduled handoff, and one later population attempt all failed in `semgrep_analyze`; none wrote a result database or demonstrated a cache hit. Their durations are not included in the population or hit summaries above.
