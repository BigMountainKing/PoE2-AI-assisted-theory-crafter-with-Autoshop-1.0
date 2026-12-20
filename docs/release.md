# Releasing a clean copy

Only publish the standalone Theory Crafter repository. A parent workspace can contain player names, account settings, unreviewed builds and cached listings. A Git archive of a reviewed commit excludes untracked working files.

1. Review `git status --short`, `git diff --cached --stat`, `git diff --cached` and the history to be published. Keep exports, live login state, personal guides, raw market responses and local paths out of every commit. An ignore rule cannot remove previously committed content.
2. Run `py audit_release.py` from the repository root. It checks staged blobs, file types, local paths and common credential patterns. Review any findings and inspect changes manually. It cannot guarantee the absence of private data.
3. Run the offline tests and Windows integration checks in the README. Check the version, revision and verified release checksums when updating PoB.
4. Review attribution and decide on a license before granting reuse rights. Confirm the repository owner, name and visibility with the maintainer before publishing.
5. Create a source ZIP from a tested commit with `git archive --format=zip --prefix=PoE2-AI-assisted-theory-crafter-with-Autoshop-1.0/ -o ../PoE2-AI-assisted-theory-crafter-with-Autoshop-1.0-source.zip HEAD`. For a portable Git copy use `git bundle create ../PoE2-AI-assisted-theory-crafter-with-Autoshop-1.0.bundle --all` after reviewing every branch and tag.
6. When authorized, sign in through GitHub's normal interface. Check the active account and existing remotes. Push only the intended branch to the confirmed repository. Never put a personal access token into a remote URL or a chat.
