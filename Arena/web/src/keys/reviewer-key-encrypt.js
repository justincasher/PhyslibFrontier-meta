// Encrypts an Anthropic or OpenAI API key in the browser, to a reviewer server's encryption key, before it is
// sent to the Arena. The Arena stores only the result, which it can't read; only the reviewer
// server holds the private half (Reviewer/app/keyholder.py decrypts it, and has the same format).
//
// Hybrid post-quantum encryption, in the X-Wing construction:
//   - ML-KEM-768 (FIPS 203), from the vendored @noble/post-quantum (noble/README.md);
//   - X25519, from the browser's own WebCrypto;
//   - the two shared secrets combined with X-Wing's combiner:
//       SHA3-256(ss_mlkem || ss_x25519 || ct_x25519 || pk_x25519 || "\.//^\");
//   - then HKDF-SHA256 to an AES-256-GCM key, which encrypts the API key, with the key's id, its
//     owner, who it reviews for and its provider as associated data. So the Arena can't move a key
//     to another owner, widen "only my changes" to everyone's, or relabel it as another provider's:
//     the reviewer would fail to decrypt it.
// An attacker has to break both ML-KEM-768 and X25519 to read a key.
//
// Ciphertext layout (then base64): version (1 byte, 2; 1 was the first format, for Anthropic keys
// only, without the provider in the associated data) || X25519 ephemeral public key (32) ||
// ML-KEM-768 ciphertext (1088) || AES-GCM nonce (12) || AES-GCM ciphertext and tag.

import { ml_kem768 } from "./noble/post-quantum/ml-kem.js";
import { sha3_256 } from "./noble/hashes/sha3.js";

const VERSION = 2;
const PROVIDERS = ["anthropic", "openai"];
const X25519_LENGTH = 32;
const MLKEM_PUBLIC_LENGTH = 1184;
const XWING_LABEL = new Uint8Array([0x5c, 0x2e, 0x2f, 0x2f, 0x5e, 0x5c]);   // \.//^\
const HKDF_INFO = new TextEncoder().encode("physlib reviewer-key v1");

/** The associated data a key is encrypted with: its id, its owner (GitHub login), its scope and its provider. */
export function associatedData(id, owner, scope, provider) {
  return new TextEncoder().encode(`physlib reviewer-key v2\n${id}\n${owner.toLowerCase()}\n${scope}\n${provider}`);
}

function concat(...parts) {
  const out = new Uint8Array(parts.reduce((total, part) => total + part.length, 0));
  let at = 0;
  for (const part of parts) { out.set(part, at); at += part.length; }
  return out;
}

function fromBase64(text) {
  return Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
}

function toBase64(bytes) {
  let text = "";
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text);
}

/** Whether this browser can encrypt keys (X25519 in WebCrypto: current Chrome, Firefox and Safari). */
export async function supported() {
  try {
    await crypto.subtle.generateKey({ name: "X25519" }, false, ["deriveBits"]);
    return true;
  } catch {
    return false;
  }
}

/** The API key encrypted to one reviewer server's public key (base64 of X25519 || ML-KEM-768). */
export async function encryptKey(publicKey, apiKey, { id, owner, scope, provider }) {
  if (!PROVIDERS.includes(provider)) throw new Error("Choose whose API key it is.");
  const recipient = fromBase64(publicKey);
  if (recipient.length !== X25519_LENGTH + MLKEM_PUBLIC_LENGTH) throw new Error("The reviewer's encryption key is malformed.");
  const pkX = recipient.subarray(0, X25519_LENGTH);
  const pkM = recipient.subarray(X25519_LENGTH);

  const { cipherText: ctM, sharedSecret: ssM } = ml_kem768.encapsulate(pkM);
  const ephemeral = await crypto.subtle.generateKey({ name: "X25519" }, true, ["deriveBits"]);
  const ctX = new Uint8Array(await crypto.subtle.exportKey("raw", ephemeral.publicKey));
  const peer = await crypto.subtle.importKey("raw", pkX, { name: "X25519" }, false, []);
  const ssX = new Uint8Array(await crypto.subtle.deriveBits({ name: "X25519", public: peer }, ephemeral.privateKey, 256));
  const shared = sha3_256(concat(ssM, ssX, ctX, pkX, XWING_LABEL));

  const hkdf = await crypto.subtle.importKey("raw", shared, "HKDF", false, ["deriveKey"]);
  const aes = await crypto.subtle.deriveKey({ name: "HKDF", hash: "SHA-256", salt: new Uint8Array(0), info: HKDF_INFO },
                                            hkdf, { name: "AES-GCM", length: 256 }, false, ["encrypt"]);
  const nonce = crypto.getRandomValues(new Uint8Array(12));
  const sealed = new Uint8Array(await crypto.subtle.encrypt(
    { name: "AES-GCM", iv: nonce, additionalData: associatedData(id, owner, scope, provider) }, aes,
    new TextEncoder().encode(apiKey)));
  shared.fill(0); ssM.fill(0); ssX.fill(0);
  return toBase64(concat(new Uint8Array([VERSION]), ctX, ctM, nonce, sealed));
}
