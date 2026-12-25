# Jess — Technical spec: bootstrap, backlog and operating notes

Part of the technical spec; see [00-overview.md](00-overview.md) for the file map and glossary. `§n` = technical spec section; [features §n] is explained in the [spec README](../README.md).

## Bootstrap tasks
1. Diff fact's FastAPI backend against the owner's FastAPI template; backport the good parts into the template.
2. Create the `jess` repo from the updated template.
3. Onboard the repo into fact, including the CI pipeline (§1.17).
4. Set up the host with the Python install script: Tailscale, Docker Compose, the `jess` host user and folder permissions (§1.14), Syncthing as a service, the updater timer, the `/srv/jess/` folder layout.
5. Create the backup bucket (R2) with its lock rule and the outside heartbeat checks, and save the recovery kit.

## Backlog and spikes
- **Build order and milestones:** settled in [00-implementation-plan.md](../../plan/00-implementation-plan.md) (design gate first, then M0–M21; stretch listed there). Each spike below is scheduled in the milestone that needs it. The plan was updated on 15/12/26 to place this revision's items (its decision 13).
- **Google account tests:** done on 23/12/26, see [google-setup.md](../../research/google-setup.md), section 9. Left: whether a Personal app's sign-in still works after 8 days, from 01/01/27.
- **Egress spike:** evaluate Hermes's iron-proxy (`ironsh/iron-proxy`) as the `egress` implementation (placeholder swapping, per-run policies, SSRF guard) before building our own. From its README on 25/12/26, not tested: policies per tenant fetched from a control plane, and names resolved before the address check; but no forwarding to another proxy (§5.5 needs it), only loopback and metadata addresses named as refused by default, and nothing on what happens to an unknown placeholder. Compare with a small proxy of our own on mitmproxy.
- **Sandbox isolation spike:** bubblewrap vs nsjail inside the hardened `sandbox` container; Playwright under per-run namespaces.
- **Claude adapter spike:** one role (drafting) through `claude-bridge`; measure latency and reliability.
- **Codex adapter:** same pattern, after the Claude spike (stretch).
- **Brain spike:** import the Hermes Obsidian vault into the brain; GBrain answer quality against a plain Postgres baseline; GBrain on Jess's Postgres; Syncthing round trip with Obsidian.
- **Confidentiality check spike** (M10): provenance tracking on real drafts; tune what counts as "belonging to the same project or person" so flags are useful, not noisy.
- **Script library architecture:** package layout, shared modules, conventions; how the code curator proposes and applies refactors.
- **CI:** adapt §1.17 to what fact already provides.
- **Budget discussion:** parked ideas in [budget-notes.md](../backlog/budget-notes.md).
- **Payments spec and spike:** research notes in [payments-notes.md](../backlog/payments-notes.md); virtual cards / agent payment programs usable by an individual in Spain (stretch).
- **Home route spike** (before M19): Tailscale container in userspace mode with an exit node and outbound proxy; Playwright through `egress` → `home-exit`; Windows exit node behaviour across sleep and reboot (§5.5).
- **Messages spike** (before M20): Baileys linked to a real account for two weeks (reconnections, history received, restrictions); Unipile for both services; what LinkedIn's EU data-access API gives (§5.7).
- **Live conversation spike** (before M20): delay and microphone behaviour (§6.5).
- **Office files comparison** (in M18): the same real deck made by Jess and by Claude Code, to improve the skill (§4.9).
- **CRM spec** (after 1.0): [crm-notes.md](../backlog/crm-notes.md).
- **Backend conventions section** (after the template update).
- **Off-site backup cleanup** beyond the size-watch card (stretch).

---

## Appendix: Operating notes (for humans, not build requirements)
- **VPS size:** about 4 vCPU and 8 GB RAM for comfortable use (Postgres, GBrain, Playwright in the sandbox and parallel agent runs); 4 GB is a tight minimum. About 40 GB of disk to start; local backups and workspaces are the parts that grow.
- **Provider:** any VPS where you can run Docker and Tailscale; keep the backup bucket at a different provider.
- **Your login on the VPS:** add your user to the `jess` group to read and edit the shared folders (§1.14).
- **Outside heartbeat:** make sure the alert goes to a channel you'll actually see when Jess is down (email or phone), not to Jess.
- **Model data policy:** review OpenRouter's privacy and provider-routing settings for your account (§4.3).
- **Security self-check:** if `jess doctor --security` reports a setting you weakened on purpose, it keeps reporting it while it's on; that's intended (§1.18).
