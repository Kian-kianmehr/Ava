# AVA Rust workspace — scaffold only

**There is no production Rust cutover.** The current repository contains Cargo workspace/crate manifests only; the crates do not yet contain migrated Rust source modules or runnable API/worker implementations.

Production Generation still runs the Python generation-service. Persian Edge TTS also remains behind the Python service boundary.

Do not deploy this workspace as the production runtime or report the Rust migration as complete. A real migration requires implementing the crate sources, adding Rust CI (`cargo check` and tests), and validating the replacement against the existing API and audio contracts before any cutover.
