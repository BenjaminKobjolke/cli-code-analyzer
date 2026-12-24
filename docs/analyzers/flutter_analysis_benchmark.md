# Flutter analysis timing benchmark

## Result

The retained change formats explicit Flutter targets relative to the Flutter package working directory before the existing quoted Windows command-length batching. It preserves the target set, package boundaries, diagnostics and failure handling. On the 71-target workload, the baseline launched three Flutter commands and the candidate launched one in all six cold and warm runs. Median total CLI time fell from 141.3 s to 55.6 s cold (60.6%) and from 130.0 s to 54.2 s warm (58.4%). The 14-target workload used one command on both sides; its median CLI time fell from 60.1 s to 52.3 s cold and 57.3 s to 50.3 s warm, but this smaller difference is not attributed to the change because package metadata was already present from the baseline sequence.

The [JSON artifact](flutter_analysis_benchmark.json) holds every accepted pair and rejected attempt, per-command durations and target counts, normalized diagnostics, exits, the separate CLI-cache samples, and the protocol trace. The raw traces and logs remain under `tickets/21573/measure/work/`.

## Frozen inputs and environment

- App HEAD: `ea08be4e2465cb61dc2c98583ffb0db4bd200a38`; its source status and Git-normalized input hashes matched before and after the benchmark.
- Small workload base: `71e5244bcbd7db26de45323d3006125734be1729`; 14 effective Flutter targets.
- Large workload base: `e88a1901b7cc127837f0a05198c609b4ae1cb5e7`; 71 effective Flutter targets. The baseline batches were 34, 34 and 3 targets; candidate batches were 71 targets in one command.
- Flutter 3.47.4, framework `9584c6713b324636289d067944a46fd6b49df14b`, engine `0e228ec8c8d2abc9fcf1d053e8a40665bb859ec7`, Dart 3.13.3, and `PYTHONHASHSEED=0`.
- Primary runs used `--only-analyzer flutter_analyze` and omitted `--output`, which bypasses the SQLite CLI result cache. Each cold trial had an empty run-owned analyzer state and no app-local Flutter-generated package/plugin metadata; its warm trial reused that pair's app, SDK, pub and populated analyzer state in a new CLI process. SDK and locked dependencies were seeded in run-owned directories. The seed paths, counts and workload manifests are in `tickets/21573/measure/cache-isolation.json` and `input-manifests.json`.
- Candidate source identity is in the artifact, including production diff SHA-256 `1b8ac5f28e2167484a176c2dccff297466605f7827649b49be678881bcd30e39`. The full production diff and test coverage are in the checkpoint history.

## Raw CLI times

Each cell lists its three baseline and candidate CLI wall times in seconds. Ranges include all three observations. Per-command wall times and exact counts are in the JSON artifact.

| Workload | State | Baseline samples | Candidate samples | Baseline median / range | Candidate median / range | Median change |
| --- | --- | --- | --- | --- | --- | --- |
| Small, 14 targets | Cold | 60.1, 58.8, 64.1 | 52.3, 50.1, 56.1 | 60.1 / 58.8–64.1 | 52.3 / 50.1–56.1 | −12.9% |
| Small, 14 targets | Warm | 58.6, 57.3, 56.0 | 50.3, 50.3, 52.8 | 57.3 / 56.0–58.6 | 50.3 / 50.3–52.8 | −12.2% |
| Large, 71 targets | Cold | 141.3, 139.7, 147.9 | 54.9, 55.6, 56.8 | 141.3 / 139.7–147.9 | 55.6 / 54.9–56.8 | −60.6% |
| Large, 71 targets | Warm | 143.6, 130.0, 129.7 | 54.2, 54.1, 57.2 | 130.0 / 129.7–143.6 | 54.2 / 54.1–57.2 | −58.4% |

For context, median duration of an individual Flutter command was 45.9 s baseline vs 40.7 s candidate in small cold runs, 43.1 vs 37.7 s small warm, 43.9 vs 42.0 s large cold, and 40.4 vs 41.2 s large warm. These per-command ranges overlap; the large-workload result comes from avoiding two repeated Flutter launches, not from making one launch reliably faster. The timing probe's `seconds` is the subprocess wall duration; `cli_seconds` includes the CLI process around those commands.

## Behavior and attribution

- All 12 baseline/candidate pairs had exactly equal normalized diagnostic multisets: app-relative path, severity, code, message, line and column. Flutter child exit was 1 for ordinary findings in every primary run; the CLI exit remained 0 under the configured policy, and no primary run had a tool failure.
- Scope and batching remained exact: 14 targets in one command for small runs; 71 targets in one command for candidate large runs. Baseline large runs used three batches. The candidate kept the existing command-length calculation and package-aware execution.
- A separate candidate protocol trace measured 34.279 s from language-server initialize to analysis progress beginning and 2.796 s of analysis progress. Flutter's own reported interval starts after server initialization and includes disposal. The trace cannot separate every startup, cache-loading and analysis component and is not included in the primary distribution.
- Two separate full-rules CLI-cache attempts each took about 64 s, exited 1 because PMD was unavailable, and launched one Flutter command. Neither showed the cache-hit message. These are misses/tool-failure observations, not CLI result-cache hits; a genuine hit remains unobserved until PMD is configured.
- Follow-up #21582 found that a run-owned Windows temp directory caused Semgrep's `semgrep-core` socketpair error. With inherited `TEMP` and `TMP`, it completed three full-rules cache populations and six genuine CLI cache hits. The [follow-up report](flutter_result_cache_benchmark.md) and [machine-readable artifact](flutter_result_cache_benchmark.json) preserve the diagnosis, earlier failed attempts and successful timings.

## Rejected attempts and decision

Twelve initial candidate attempts using D:-spelled SDK cache paths failed while Flutter tried to access a nested SDK asset, before analysis. They were excluded and rerun using the Q: checkout spelling shared by the valid baseline traces. The candidate's independent analyzer state was empty at each accepted cold start and reused for its warm run. The same per-pair run-owned SDK and pub roots were retained so absolute package-config references stayed stable.

Retain the relative-target candidate: all diagnostics and finding exit classifications match, target coverage is unchanged, and the 71-target speedup repeats across every cold and warm pair without a material regression in the small workload. The separately measured full-rules CLI result-cache series is documented below. No managed operating-system cache was labeled cold, and shared user caches, antivirus settings and scheduled tasks were not changed.

## Reproduction for app #21540

Use the frozen app root and the exact cache seed layout documented in `tickets/21573/measure/README.md`. That note also describes the sibling local-dependency layout and isolation checks. From the scratch app root, point the variables below at the selected analyzer checkout and a fresh trace path. Keep the environment and app root fixed across baseline and candidate runs:

```powershell
$env:FVM_CACHE_PATH = '<run-owned FVM cache>'
$env:PUB_CACHE = '<run-owned pub cache>'
$env:ANALYZER_STATE_LOCATION_OVERRIDE = '<run-owned analyzer state>'
# Keep the inherited TEMP and TMP values on this Windows setup.
$env:PATH = '<PMD bin directory>;' + $env:PATH
$env:PYTHONHASHSEED = '0'
$analyzerPython = '<compatible Python interpreter>'
$analyzerMain = '<absolute analyzer checkout>\main.py'
$benchmarkProbe = '<absolute analyzer checkout>\tools\measure_flutter_analysis.py'
$sampleTrace = '<new absolute run-owned trace.json>'
```

Small workload commands:

```powershell
$env:CLI_ANALYZER_CHANGED_SINCE = '71e5244bcbd7db26de45323d3006125734be1729'
& $analyzerPython $analyzerMain --language flutter --path . --only-changed --only-analyzer flutter_analyze --rules code_analysis_rules.json --format json
& $analyzerPython $benchmarkProbe $analyzerMain $sampleTrace --language flutter --path . --only-changed --only-analyzer flutter_analyze --rules code_analysis_rules.json --format json
```

Repeat with large workload base `e88a1901b7cc127837f0a05198c609b4ae1cb5e7`. For the separate full-rules cache experiment, keep the PMD bin directory ahead of inherited `PATH`, omit `--only-analyzer flutter_analyze`, add `--output <fresh scratch output directory>`, and run the probe three times against that output directory with distinct trace paths. Use a new output directory for each independent population. Count a hit only when the CLI emits `Using cached results (no fresh analysis)` and the trace contains zero Flutter commands. Do not mix that result with warm Flutter execution.
