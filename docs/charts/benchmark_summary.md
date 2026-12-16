# Chapter 4 Benchmark Summary (Table 4.1)

- **Generated (UTC):** `2026-12-16T07:17:43.462499+00:00`
- **Database:** `C:\AntiGravity_Projects\BTL_IOT\gateway\data\iot_local.db` (`include_mock=False`)
- **Telemetry Samples Analyzed:** `1142` (Normal=648, Warning=7, Anomaly=487)

| No. | Metric | No. of trials | Mean | Min / Max | Target |
|---:|---|---:|---|---|---|
| 1 | End-to-End Telemetry Latency (ms) | 1142 | 236.04 ms | 0.04 / 3813.45 ms | < 1000 ms |
| 2 | CoreIOT Remote Control (RPC) Latency (ms) | 6 | 3.45 ms | 2.01 / 4.90 ms | < 2000 ms |
| 3 | Local Web App Control Latency (ms) | 6 | 3.61 ms | 1.99 / 4.83 ms | < 500 ms |
| 4 | Serial Sequence Packet Loss Rate (%) | 1142 pkts (5 sess.) | 0.00 % | 0.00 / 0.00 % | < 1.0 % |
| 5 | AI Model Test Accuracy (%) | 20 | 95.00 % | N/A (single split) | >= 90.0 % |
| 6 | AI Single-Sample Inference Latency (ms) | 1000 | 21.71 ms | 18.04 / 60.64 ms | < 50 ms |
