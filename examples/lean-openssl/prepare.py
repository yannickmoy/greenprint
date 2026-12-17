#!/usr/bin/env python3
"""Build skeleton.json for AxiomMath/lean-openssl, the Lean 4 model of OpenSSL's TLS 1.3 client.

    python prepare.py --repo LEAN_OPENSSL_CHECKOUT [-o skeleton.json] [--size 38]

LEAN_OPENSSL_CHECKOUT  a clone of https://github.com/AxiomMath/lean-openssl (Apache-2.0)

The repository has no blueprint, so the skeleton comes from the code: greenprint reads the Lean
sources, follows the uses from the three top-level results and keeps the milestones of the
dominator tree (see greenprint/skeleton.py).

Scope, which the blueprint's notice repeats: this repository is the SPECIFICATION side of the
verification that Axiom Math and the OpenSSL Foundation announced on 16 December 2026. It defines
what a correct TLS 1.3 client is and proves one security property of the RSA-PSS verifier. The
proof that OpenSSL's WebAssembly build meets this specification -- the ~11 million lines of Lean
in the announcement -- is not in this repository. The only `VerifiedImplementation` here is the
spec compiled and checked against itself.

`RsaPss/Proofs/` is pruned before the dominator tree is built. The project's own README names the
trusted files to audit and ships `tools/security-proofs/CheckRsaPss.lean` to check that the
theorem statement uses nothing from `Proofs/`, so the proof internals are deliberately out of
scope here too.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from greenprint.leanscan import Project           # noqa: E402
from greenprint.skeleton import build             # noqa: E402

REPO = "https://github.com/AxiomMath/lean-openssl"
FOLDERS = ["spec", "spec-framework", "security-proofs", "theory", "tls-app"]

# The spec compiled (the repository's only verified implementation), the spec itself, and the
# one security theorem.
ROOTS = ["TlsReference.verified", "Spec.TlsConn.spec", "RsaPss.pss_security"]

PINS = [
    # What "correct" means at all.
    "Spec.Implementation", "Spec.VerifiedImplementation", "Spec.Partial", "Spec.Assumptions",
    "Spec.Implementation.run",
    # What an application calling the library sees.
    "Spec.TlsConn.Config", "Spec.TlsConn.Call", "Spec.TlsConn.Result", "Spec.TlsConn.Event",
    "Spec.TlsConn.State", "Spec.TlsConn.step", "Spec.TlsConn.setup", "Spec.TlsConn.errorCode",
    # The handshake and the driver that suspends and resumes it.
    "Spec.TlsConn.handshake", "Spec.TlsConn.resume", "Spec.TlsConn.continueHandshake",
    "Spec.TlsConn.receiveRecords", "Spec.TlsConn.keyShare",
    # Whose certificate the client accepts.
    "Spec.TlsConn.verifyServerCertificate", "Spec.TlsConn.verifyServerSignature",
    "Spec.CertChain.validatePath", "Spec.TlsClient.clientChecks",
    # Transcript, secrets and record protection. (`deriveSecret` is not reachable from the
    # client: the handshake uses `expandLabel` with the individual labels.)
    "Spec.Tls13.transcriptHash", "Spec.Tls13.expandLabel", "Spec.Tls13.verifyData",
    "Spec.Tls13.Suite", "Spec.Tlsrecord.protect", "Spec.Tlsrecord.unprotect",
    "Spec.Tlsrecord.perRecordNonce",
    # The schemes themselves.
    "Spec.Aes.aes", "Spec.Fips203.KeyGen_internal", "Spec.X25519MlKem768.clientKeyGen",
    "Spec.X25519MlKem768.clientDecaps",
    # The signature scheme the security proof is about.
    "Spec.RsaVerify.pssVerify", "RsaPss.pssSign", "RsaPss.scheme", "Machine.Prog",
]

# The spec instantiates the framework's two structures at its own types, so both names appear
# twice over; `node_id` would otherwise number them `-2`.
IDS = {
    "Spec.Implementation": "Implementation",
    "Spec.TlsConn.Implementation": "TlsImplementation",
    "Spec.VerifiedImplementation": "VerifiedImplementation",
    "Spec.TlsConn.VerifiedImplementation": "TlsVerifiedImplementation",
}

CHAPTERS = [
    ("claim", "What this repository contains, and what it does not", ""),
    ("obligation", "What it means for a client to be correct", "spec-framework/Implementation.lean"),
    ("calls", "What an application sees when it calls the library", "spec/tls/Connection.lean"),
    ("handshake", "The handshake, from ClientHello to application traffic", "spec/tls/Client.lean"),
    ("identity", "Deciding whose certificate to accept", "spec/tls/Messages/Authentication.lean"),
    ("secrets", "From the transcript to the record keys", "spec/tls/KeySchedule.lean"),
    ("crypto", "The cryptographic schemes the client uses", "spec/signature/"),
    ("rsapss", "A security proof for the RSA-PSS verifier", "security-proofs/rsa-pss/RsaPss.lean"),
]

# Chapter of each node, by declaration name then by file (first match wins).
BY_NAME = [
    ("Spec.Implementation", "obligation"),
    ("Spec.VerifiedImplementation", "obligation"),
    ("Spec.Partial", "obligation"),
    ("Spec.Assumptions", "obligation"),
    ("TlsReference.", "claim"),
    ("Spec.TlsConn.spec", "claim"),
    ("Spec.TlsConn.Implementation", "claim"),
    ("Spec.TlsConn.VerifiedImplementation", "claim"),
    ("Spec.Tls13.", "secrets"),
    ("Spec.Tlsrecord.", "secrets"),
    ("RsaPss.", "rsapss"),
    ("Machine.", "rsapss"),
]
BY_FILE = [
    ("spec-framework/", "obligation"),
    ("spec/tls/Connection/Driver", "handshake"),
    ("spec/tls/Messages/ClientHello", "handshake"),
    ("spec/tls/Connection", "calls"),
    ("spec/tls/Calls", "calls"),
    ("spec/tls/Config", "calls"),
    ("spec/tls/Events", "calls"),
    ("spec/tls/Client", "handshake"),
    ("spec/tls/Messages/", "identity"),
    ("spec/tls/CertificatePolicy", "identity"),
    ("spec/pki/", "identity"),
    ("spec/tls/KeySchedule", "secrets"),
    ("spec/tls/Records/", "secrets"),
    ("security-proofs/", "rsapss"),
]


def chapter_of(decl: str, file: str) -> str:
    for prefix, ch in BY_NAME:
        if decl == prefix or decl.startswith(prefix):
            return ch
    for prefix, ch in BY_FILE:
        if file.startswith(prefix):
            return ch
    return "crypto"


NOTICE = (
    "These pages explain \\textsc{lean-openssl}, the Lean 4 specification that Axiom Math and the "
    "OpenSSL Foundation released on 16 December 2026 alongside their announcement of a formal proof "
    "of functional correctness for the OpenSSL TLS 1.3 client. Read the scope carefully, because the "
    "repository and the announcement are not the same artifact. This repository says what a correct "
    "client \\emph{is}: a model of the TLS 1.3 client of OpenSSL 4.1.0, written in Lean, together with "
    "the condition an implementation must meet to agree with it. The proof that OpenSSL's own code "
    "meets that condition \u2014 the roughly 11 million lines of Lean over 345,000 lines of WebAssembly "
    "described in the announcement \u2014 is \\emph{not} here, and the release makes no statement about "
    "publishing it. The only implementation in the repository that carries the correctness proof is "
    "\\texttt{TlsReference.verified}, which is the specification compiled and checked against itself; "
    "its proof obligation is discharged by the identity function. Three further limits are worth "
    "keeping in mind: correctness is \\emph{partial}, claiming nothing about runs that do not finish; "
    "it is stated for one fixed configuration of the client, not for OpenSSL's options in general; and "
    "the RSA-PSS theorem proves standard rather than strong unforgeability, over a cost model whose "
    "prices the authors chose themselves and did not prove to match real hardware. The project's own "
    "README states these RSA-PSS limitations and says that AI agents wrote that proof. The statements "
    "below were written by a language model from the Lean source and checked against it by separate "
    "model calls; nobody has independently reviewed either the Lean or this blueprint."
)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True, help="a clone of AxiomMath/lean-openssl")
    ap.add_argument("--size", type=int, default=48)
    ap.add_argument("-o", "--output", default="skeleton.json")
    a = ap.parse_args()
    root = Path(a.repo)
    out = Path(a.output)
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                            capture_output=True, text=True).stdout.strip()

    project = Project(root, FOLDERS)
    scanned = len(project.decls)
    # The project ships a tool asserting the theorem statement uses nothing from Proofs/; keep the
    # blueprint on the trusted surface rather than the proof internals.
    project.decls = {k: v for k, v in project.decls.items() if "/Proofs/" not in v.file}
    print(f"{scanned} declarations scanned, {len(project.decls)} outside RsaPss/Proofs/")

    sk = build(project, ROOTS, size=a.size, pins=PINS,
               title="OpenSSL's TLS 1.3 client: what Lean says a correct one is",
               doc_source="docstrings", undocumented=0,
               lean={"root": os.path.relpath(root.absolute(), out.absolute().parent),
                     "repo_url": REPO, "commit": commit})
    sk["home"] = REPO
    sk["notice"] = NOTICE
    sk["chapters"] = [{"id": i, "title": t, "part": p} for i, t, p in CHAPTERS]
    for n in sk["nodes"]:
        n["chapter"] = chapter_of(n["decl"], n.get("file", ""))

    rename = {n["id"]: IDS[n["decl"]] for n in sk["nodes"] if n["decl"] in IDS}
    if rename:
        for n in sk["nodes"]:
            n["id"] = rename.get(n["id"], n["id"])
        for e in sk["edges"]:
            e["from"] = rename.get(e["from"], e["from"])
            e["to"] = rename.get(e["to"], e["to"])
        for f in sk["fragments"]:
            f["nodes"] = [rename.get(i, i) for i in f["nodes"]]
        assert len({n["id"] for n in sk["nodes"]}) == len(sk["nodes"]), "duplicate node id"
    sk["sources"] = [
        {"id": "docstrings", "title": "the docstrings of the Lean code", "author": "Axiom Math",
         "url": REPO, "licence": "Apache-2.0", "authority": "author", "reuse": "quote"},
        {"id": "readmes", "title": "the repository's README files, including spec/README.md and "
                                  "security-proofs/rsa-pss/README.md", "author": "Axiom Math",
         "url": REPO, "licence": "Apache-2.0", "authority": "author", "reuse": "quote"},
    ]
    out.write_text(json.dumps(sk, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(sk['nodes'])} nodes in {len(sk['chapters'])} chapters, {len(sk['edges'])} edges; "
          f"{dict(Counter(n['chapter'] for n in sk['nodes']))}")
    print(f"Wrote {out}. Next: greenprint blueprint {out} --analyse-only")


if __name__ == "__main__":
    main()
