# @noble post-quantum and hashes (vendored)

Only the files ML-KEM-768 and SHA3-256 need, for `../../reviewer-key-encrypt.js`, which encrypts a reviewer key in the browser.
They are served from the Arena itself, so the page loads no code from elsewhere, and are loaded only when someone adds a key.

| Package | Version | Files | npm integrity (of the package's tarball) |
| --- | --- | --- | --- |
| [@noble/post-quantum](https://github.com/paulmillr/noble-post-quantum) | 0.7.1 | `ml-kem.js`, `_crystals.js`, `utils.js` | `sha512-+P9981IiAnVh+rmcubozzVwrEy3XsN/tMhTnvsjV9VDaYpOnNCqWqKo2FLWxbu92YHfjGIlE5XnW175UK+ln+Q==` |
| [@noble/hashes](https://github.com/paulmillr/noble-hashes) | 2.4.0 | `sha3.js`, `utils.js`, `_u64.js` | `sha512-X5XaVWZIBCT7HHZGm5I7ZQXDwLG+bGXuSrMQAW+7Zvl87h1kmc1ZB1VSRJcpUfoUrGQp4Fkoxm5kZ+Ms+aW+eA==` |
| [@noble/curves](https://github.com/paulmillr/noble-curves) | 2.4.0 | `utils.js`, `abstract/fft.js`, `abstract/modular.js` | `sha512-P4/62zrgfH33CneE3Dn4WhJVA22YUU0eR51wKIan4NVRvwsA0YnPTwWGpNbpuacSujmSFLvyzpyuR30+fbq2Ew==` |

The files are as published, with two changes: imports of other `@noble/...` packages are rewritten as relative paths (`../hashes/sha3.js`), so the browser loads them without a bundler or import map, and the `//# sourceMappingURL` lines are removed (the maps aren't included). Each package's `LICENSE` (MIT) is beside its files.

X25519, HKDF and AES-GCM come from the browser's own WebCrypto, not from these files.
