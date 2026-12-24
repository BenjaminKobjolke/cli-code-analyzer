# Flutter result-cache benchmark follow-up

## Result

The requested rerun did not produce a valid cache population or hit. PMD 7.17.0 and Java 17.0.2 were available, and the frozen 71-target app workload was reproduced with Flutter 3.47.4. The three attempts in the initial series, one retry after the scheduled handoff, and one fresh population retry in this run all failed because the configured `semgrep_analyze` rule reported `Semgrep failed (exit 2)`. The CLI therefore did not write its violation database. A direct scan of all 71 frozen targets succeeded under the default environment, and each planned environment override succeeded when tested alone. The combined benchmark environment returned `<ERROR: missing output>` with exit 2 both through file redirection and through the analyzer subprocess path; the environment interaction is not isolated. No cache-hit timing or savings can be claimed.

The [machine-readable artifact](flutter_result_cache_benchmark.json) records all five failed attempts, the full normalized Flutter diagnostic multiset, exits, timing boundaries, versions and frozen input hashes. None of the nine requested samples was valid; four intended samples remain unstarted. Each resumed run stopped after one failed population, as required by the plan. Raw machine-specific logs, traces and source/dependency status are in the ignored `tickets/21582/measure/` folder.

## Samples

Each attempt launched one Flutter command for the same 71 targets and returned exit 1. The Flutter diagnostics in the three original traces were identical (one INFO, four WARNING and six additional INFO findings). The CLI JSON reported no cacheable violations and one `semgrep_analyze` failure. No cache-hit message appeared, and no SQLite cache file was created.

| Attempt | Outer seconds | CLI seconds | Flutter seconds | CLI exit | Cache hit |
| --- | ---: | ---: | ---: | ---: | --- |
| 1 | 89.108 | 88.728 | 72.922 | 1 | No |
| 2 | 74.572 | 74.024 | 62.830 | 1 | No |
| 3 | 61.223 | 60.788 | 50.740 | 1 | No |
| Retry population (series 2) | 59.164 | 58.068 | 49.195 | 1 | No |
| Retry population (series 3) | 59.749 | 59.461 | 51.053 | 1 | No |

These are unsuccessful full-rules attempts, not population samples. Across all five unsuccessful attempts, median outer duration was 61.223 seconds (range 59.164–89.108) and median CLI duration was 60.788 seconds (range 58.068–88.728). The two retries took 59.164 and 59.749 seconds outer. None of these durations is attributed to cache reuse. The run held its FVM, Pub and analyzer state in run-owned directories. It did not claim cold OS or filesystem caches.

## Inputs and replay

The scratch app was checked out at `ea08be4e2465cb61dc2c98583ffb0db4bd200a38`. Its `pubspec.lock` hash was `06d83bd7d56305f409c79d0073f3f975619bb4d9460551aae2658fe7d2512f67`; the rules hash was `c0c4e8b52a7887f7dc31f89b912dc2260e4a144f58be9f61783dbeb36ef68706`. All 71 target content hashes matched the archived manifest. The analyzer checkout was `6165584fb520cffc5b08d5074c964cf7ca399b16`.

After Semgrep can complete successfully in the full-rules CLI, repeat from the scratch app root. Keep the environment and app root fixed, use the PMD bin directory before the inherited PATH, create one new output directory per independent series, and reuse each directory only for that series' population plus two repeats:

```powershell
$env:PATH = '<PMD bin directory>;' + $env:PATH
$env:CLI_ANALYZER_CHANGED_SINCE = 'e88a1901b7cc127837f0a05198c609b4ae1cb5e7'
$env:PYTHONHASHSEED = '0'
$env:FVM_CACHE_PATH = '<run-owned FVM cache>'
$env:PUB_CACHE = '<run-owned Pub cache>'
$env:ANALYZER_STATE_LOCATION_OVERRIDE = '<run-owned analyzer state>'
$env:TEMP = '<run-owned temp>'
$env:TMP = $env:TEMP
$analyzerPython = '<compatible Python interpreter>'
$benchmarkProbe = '<analyzer checkout>\tools\measure_flutter_analysis.py'
$analyzerMain = '<analyzer checkout>\main.py'
$sampleTrace = '<new trace path for this invocation>'
$seriesOutput = '<series output directory; same for its three invocations>'
& $analyzerPython $benchmarkProbe $analyzerMain $sampleTrace --language flutter --path . --only-changed --rules code_analysis_rules.json --output $seriesOutput --format json
```

Capture process stdout, stderr, exit, duration and the probe trace for every invocation. Count a hit only when stderr contains `Using cached results (no fresh analysis)` and the trace has zero Flutter commands. A tool failure or failed trace makes the attempt unsuccessful; do not report its duration as a cache hit.

## Limitation

The blocker was `semgrep_analyze`, not PMD. The latest retry had an empty stderr file and a CLI failure record of `Semgrep failed (exit 2)`; its timing trace showed one Flutter command over 71 targets and no CLI cache hit. The failure is isolated from the frozen target content, but its environment interaction is not isolated: the direct scan and individual planned environment overrides passed, while the combined planned environment failed with `<ERROR: missing output>` through both file redirection and the analyzer subprocess. Raw diagnostic outputs and the analyzer-only reproduction are retained in the ignored run folder. The original source app also had local README and documentation changes after the archived clean snapshot, but the benchmark used a clean commit checkout and the frozen target hashes matched. Detailed local dependency fingerprints and statuses are retained in the ignored run manifest.
