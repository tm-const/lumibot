# Private Linux deployment preparation

No remote server was provisioned or deployed. Prepare a conventional Linux host
with compatible Docker/Compose, adequate disk for the measured image/state/
backups, and private administration. Start conservatively with two CPU cores
and 4 GB RAM for one small research instance; this is a provisional operating
allowance, not measured production capacity. Size retained data and encrypted
backup storage from licensed workloads and measured growth.

Restore the reviewed source checkpoint, pinned upstream SHA and dependency
locks together. Build the image locally/on an authorized build host. Configure
role credentials through your own secret manager and runtime-mounted files;
grant read access only to the intended service/container identity. Do not place
secrets in Git, image layers, build arguments or command-line tokens.

Validate the Compose model using an explicit environment selection. Default
demo binds host loopback 8765; observed research uses its own volume and loopback
8767. Database and worker interfaces have no published ports. The named bridge
supports Docker Desktop/Linux host access; outbound restriction is enforced in
research workers, not falsely inferred from bridge naming. Add host-level egress
policy if an operator deployment requires stronger API-process isolation.

Prefer a private SSH tunnel to the loopback listener or an existing authenticated
private access proxy. For a nonlocal browser origin, use trusted HTTPS, set the
exact origin and Secure-cookie flag, and forward the expected Host. Uvicorn does
not trust arbitrary forwarded headers. Do not disable certificate verification,
open public database ports or publish the dashboard publicly as a shortcut.

Review migration status and take/verify a recoverable backup before an upgrade.
Stop only the selected application service, preserve named volumes, start the
reviewed candidate and check liveness/readiness/authenticated operational status.
An unhealthy candidate must not authorize research/AI/paper readiness. Roll back
matching code/dependencies and a verified isolated restore rather than editing
an unsupported database or deleting operator state. Never use `down -v` against
live operator volumes.

The private-deployment gate is still conditional on remaining security advisory,
hosted CI, container advisory scanning and sustained operational qualification. Local encrypted fixture restoration is verified; host-loss and real-paper recovery remain pending. Continuous paper testing remains
blocked by Phase 7, and no Compose setting enables submission. This preparation
does not authorize an external deployment, paid host or real-money operation.
