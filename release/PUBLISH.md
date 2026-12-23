# Crust performance preview release gate
This directory prepares the approved purpose-limited binary/VSIX terms. It does not
replace the repository source license. Do not label this an open-source release.

1. From the final reviewed main commit, run Crust release preview via workflow_dispatch.
2. Download all four binary archives and the VSIX from that one successful run.
3. Confirm the embedded preview license, finish the per-platform third-party audit,
   record signing status, and generate a manifest listing exact tag/name/SHA-256
   for each allowed file. Exclude CI logs and temporary content from public uploads.
4. Require successful native benchmark CI. Treat stock Agave replay separately;
   if unverified, document it and do not submit leaderboard claims.
5. Publish only these reviewed packages and manifest as a prerelease. Source zips
   and the source repository keep their own terms, listed in LICENSING.md.
   Do not replace the existing v.1.0 tag or auto-publish from a pull request.
