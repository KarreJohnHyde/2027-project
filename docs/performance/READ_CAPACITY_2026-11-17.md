# Bounded synthetic read-client measurements

Share with caveats. These are five 10-second request-issuing windows, with in-flight requests drained afterward, on one synthetic account/case per disposable API. They include input/role/not-found refusals. They are not multi-user upload/inference or sustained clinical-workflow capacity. GPU and optional NLP were disabled; no CPU burners ran.

| Read clients | GET attempts | Request p50 / p95 / p99 (s) | Sign-in p99 (s) | Peak API RSS (MiB) | Peak DB connections |
| --- | --- | --- | --- | --- | --- |
| 1 | 72 | 0.006 / 0.684 / 3.184 | 0.289 | 737 | 2 |
| 4 | 248 | 0.011 / 0.354 / 5.005 | 0.405 | 842 | 3 |
| 8 | 237 | 0.024 / 1.006 / 10.678 | 0.383 | 848 | 5 |
| 16 | 383 | 0.078 / 1.051 / 14.416 | 0.650 | 860 | 8 |
| 32 | 424 | 0.369 / 2.770 / 16.591 | 0.837 | 878 | 15 |

All measured profiles had zero server/transport failures, database pool timeouts and RAM-guard stops. Non-200 refusals remain in the source status counts; this does not mean every requested workflow was available. Quantiles pool routes and use the higher empirical order statistic, rounded to milliseconds; sign-in probes are separate. Values were independently recomputed with NumPy from retained latency inputs. Short windows, small tail samples, one account/case and changing route mix limit generalization. No latency SLO or production concurrency limit was established.

The original round measured the Windows venv launcher RSS and is explicitly corrected in `m1-read-capacity/measurement-correction.json`. Its original inputs/harness are preserved. This corrected round samples the verified API TCP-listener PID; RSS is a working-set measure, not unique physical memory.

Source: [corrected measurement record](../../artifacts/master-directive-2026-11-17/m1-read-capacity-v2/record.json), with per-profile status counts, cold start, RAM guard observations, source hashes and raw latency input digests. No clinical model accuracy or complete M1 acceptance follows. CPU/memory admission, physical worker supervision and mixed write/inference/fault workloads remain open.
