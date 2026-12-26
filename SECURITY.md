# Security

CXscale runs on your own computer. Its window is a small web server that listens on `127.0.0.1` only, answers only
requests addressed to `127.0.0.1` or `localhost`, and refuses changes that don't carry its own header, so a web page
you visit can't drive it, and no page can show it in a frame. It reaches the internet only when you ask it to: downloading the LDraw library, fetching a
set's parts list from Rebrickable (its published files, or its API with your key), or looking a set up in LDraw's
model repository. Your Rebrickable key is kept in
`~/.cxscale/settings.json` and sent only to Rebrickable.

## Reporting a vulnerability

Please don't open a public issue. Use the repository's **Security** tab, **Report a vulnerability** (GitHub's
private reporting), with what you found and how to reproduce it. You'll get an answer within a week.

Only the latest release gets security fixes.
