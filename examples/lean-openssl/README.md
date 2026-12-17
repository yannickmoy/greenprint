# The Lean model behind a "formally verified OpenSSL" claim

[AxiomMath/lean-openssl](https://github.com/AxiomMath/lean-openssl) (Apache-2.0) was released on
16 December 2026, alongside Axiom Math and the OpenSSL Foundation's announcement of the first
formal proof of functional correctness for the OpenSSL TLS 1.3 client.

This example builds a blueprint for it from the Lean code alone: 48 milestones in 8 chapters,
drawn from 4,986 declarations, with a plain-language layer for a reader who knows what a browser
and a password are.

## What the repository establishes

The repository is the **specification** side of that announcement. It defines what a correct TLS
1.3 client is, and proves one security property of the RSA-PSS verifier. The proof that OpenSSL's
WebAssembly build meets the specification — the ~11 million lines of Lean over 345,000 lines of
WebAssembly the announcement describes — is not in it, and the release says nothing about
publishing it.

`Spec.VerifiedImplementation` is the correctness obligation: a program, a predicate naming the
runs covered, and a proof that wherever the specification finishes, the program finishes with the
same results and events in the same order. The repository contains exactly one value of that
type, `TlsReference.verified`, and it takes the implementation to be the specification itself:

```lean
public def verified (primaryDrbgAddress : Vector UInt8 4) : VerifiedImplementation primaryDrbgAddress where
  impl := spec primaryDrbgAddress
  correct _ _ _ _ _ _ h := h
```

The obligation is discharged by the identity function, because the hypothesis and the conclusion
are the same proposition. That is sound and it yields a runnable reference client, which the
repository's HTTPS example uses; it is not a statement about any other program. A proof about
OpenSSL's own code would be a second value of the same type.

Three further limits, all stated by the project itself, are in the blueprint's notice: correctness
is partial, claiming nothing where the specification does not finish; it covers one fixed
configuration; and the RSA-PSS theorem gives standard rather than strong unforgeability over a
cost model whose prices the authors chose and did not show to match real hardware.

## What is most useful in it

Not the correctness claim, but the **260 recorded departures from the standards** — 154 marked
`OpenSSL deviates from`, 106 marked `Unspecified in`, across RFC 5280, RFC 9846 and sixteen
others. Each one is a place where reading the RFC would predict the wrong behaviour. Three that
the blueprint explains:

- an IPv4 address given as the host name is matched as a DNS name, wildcards included, and never
  against an `iPAddress` entry (`verifyServerCertificate`, against RFC 9525 §6.1.1);
- after an ignored alert, a later `close_notify` is reported to the application as a truncation
  rather than a clean close (`errorCode`, against RFC 9846 §6);
- in middlebox compatibility mode, OpenSSL's default, the client installs its write keys late
  enough that an alert about the server's flight goes out in plaintext (`handshake`, against
  RFC 9846 Appendix A.1).

The record layer carries a substantive gap of its own: `protect` checks that the sequence number
has not run out, but never rekeys at the earlier AES-GCM usage bound RFC 9846 §5.5 requires.

`spec/tls/CertificatePolicy.lean:127` is the one place found where the model knowingly differs
from OpenSSL rather than from a standard: for a leaf key OpenSSL can decode but `keyStrongEnough`
cannot read, OpenSSL validates the path first and sends `unknown_ca` or `illegal_parameter`, where
the model sends `bad_certificate`.

## How it was made

1. **Skeleton** (`prepare.py` → `skeleton.json`). greenprint read the Lean sources, followed the
   uses from `TlsReference.verified`, `Spec.TlsConn.spec` and `RsaPss.pss_security`, and kept 48
   milestones of the dominator tree. `RsaPss/Proofs/` is pruned first: the project names the
   trusted files to audit and ships `tools/security-proofs/CheckRsaPss.lean` to assert the theorem
   statement uses nothing from there, so the proof internals are out of scope here too. That
   leaves a closure of 1,074 declarations. Chapters were named by hand after the modules.

2. **Prose.** Each statement and definition was written from the Lean text. No `sorry`, `admit`,
   `native_decide` or `axiom` appears anywhere in the repository.

3. **Back-check.** Separate model instances compared each of the 48 informal statements with its
   Lean declaration. The first pass returned 45 match, 2 mismatch, 1 unclear: `verified` claimed
   it was the only inhabitant of the correctness type, which is true of the repository but not
   something that declaration states; `protect`'s fourth rejection was off by one, the content-type
   byte appearing on both sides of the Lean comparison and cancelling; and `clientChecks` gave a
   reason for exempting the last certificate's signature that the code does not state. All three
   were corrected and rechecked. **All 48 now match.**

4. **Plain language.** `greenprint explain` wrote the reader-facing layers: a plain title and
   summary for each result, a story in 7 illustrated steps, and a 17-term glossary. All of it is
   in `explanations.json`, which is the file to edit.

   The story's last step carries the weight. The header reads "48 of 48 formalised in Lean" —
   true of the statements, and easy to misread — so that step says what the count cannot see:
   that the only program carrying the stamp is the specification compared with itself, and that
   the proof about OpenSSL's code is elsewhere.

## Running it again

```sh
git clone https://github.com/AxiomMath/lean-openssl ../../../lean-openssl
git -C ../../../lean-openssl checkout a539d749c64cc7b23d894fa443c4c766e073c321
python prepare.py --repo ../../../lean-openssl
greenprint blueprint skeleton.json --answers model -o blueprint/src --store blueprint/blueprint-store.json
greenprint explain --answers model
greenprint build
```

With `--answers model` no model is called: the saved answers are used and any missing one is
written as a prompt in `model/prompts/`. Drop `--answers` to have a model write everything afresh.
`greenprint blueprint skeleton.json --analyse-only` runs the Lean side alone, with no model at all.

This is the first example whose `[explain] purpose` is set in `greenprint.toml`. The default
purpose line describes a development in pure mathematics, which this one is not; it has to stay an
accurate description of the work, and it does not switch off any provider's filter.
