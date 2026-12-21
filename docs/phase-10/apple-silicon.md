# Apple Silicon and constrained local operation

The development environment uses Python 3.12.16 on ARM64. The local Docker
daemon reports aarch64, and the Phase 10 candidate was built natively for
linux/arm64 with the existing numerical/ML dependencies. No x86 emulation,
GPU runtime or new system package was required for the qualified smoke path.

The recorded Linux runtime pins come from the actual successful candidate,
not from assuming macOS wheels are portable. `terminal/requirements-linux-arm64.lock.txt`
pins runtime versions; local packages install separately without dependency
resolution, and `pip check` verifies compatibility. The dependency layer is
separate from frequently edited application source to avoid full reinstalls.
These are version pins, not a complete hash-verified binary artifact lock.

Start one selected application instance on an 18 GB development machine.
Container ceilings are two CPUs, 2 GB RAM, 128 PIDs and a four-job backlog, with
one research subprocess. Numerical thread counts are limited to one inside the
image. Heavy models/optimizations remain explicit bounded jobs, never startup
tasks. Optional research/ml selects one advanced instance; no GPU is required.

The first qualified image started in approximately 9.34 seconds, ran as UID
10001, completed a synthetic Monte Carlo job, retained data/results over restart,
and marked a forcibly interrupted job without publishing a result. The initial
Docker-internal network made published host access unreachable on this Docker
Desktop setup despite healthy in-container probes. A named private bridge with
loopback-only port publication corrected that verified integration failure.
Worker network denial remains independent; the bridge does not claim to block
all API-process egress.

The Phase 9 small model worker measured about 228 MB peak RSS; that and the
container smoke test do not qualify peak multi-user load or a large-universe
workload. Leave memory for the OS/editor and avoid starting unrelated optional
instances. Do not delete shared caches to obtain a cold benchmark. Actual image
sizes, further performance and soak evidence belong in the final readiness report.
