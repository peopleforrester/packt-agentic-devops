# ABOUTME: Checks every ACME ClusterIssuer carries an email Let's Encrypt will accept, or none,
# ABOUTME: because a refused contact leaves cert-manager-issuers Degraded for the whole build.
#
# Let's Encrypt refuses account registration for a contact on a reserved domain such as
# example.com, and cert-manager cannot parse a REPLACE_WITH_* placeholder. Either one leaves the
# ClusterIssuer, and with it the cert-manager-issuers Application, Degraded. The email field is
# optional: an ACME account registers with no contact at all.
import os

import yaml

from conftest import REPO_ROOT

ISSUERS = os.path.join(
    REPO_ROOT, "solution", "platform", "1-foundation", "cert-manager-issuers", "manifests",
    "clusterissuers.yaml",
)

# RFC 2606 and RFC 6761 reserve these, so no mail is ever delivered to them.
RESERVED_DOMAINS = ("example.com", "example.net", "example.org")
RESERVED_TLDS = (".example", ".invalid", ".localhost", ".test", ".local")


def _acme_issuers():
    with open(ISSUERS, encoding="utf-8") as handle:
        docs = [d for d in yaml.safe_load_all(handle) if d]
    return [d for d in docs if d.get("kind") == "ClusterIssuer" and "acme" in d.get("spec", {})]


def _domain_reason(domain):
    domain = domain.lower()
    if any(domain == d or domain.endswith("." + d) for d in RESERVED_DOMAINS):
        return f"is on the reserved domain {domain}"
    if domain.endswith(RESERVED_TLDS):
        return f"is on the reserved top-level domain of {domain}"
    return None


def _rejected_reason(email):
    if "REPLACE_WITH" in email or "@" not in email:
        return "is a placeholder, not a parseable address"
    return _domain_reason(email.rsplit("@", 1)[1])


def test_there_is_an_acme_issuer_to_check():
    assert _acme_issuers(), "no ACME ClusterIssuer found; the email check below would prove nothing"


def test_acme_issuers_carry_no_reserved_or_placeholder_email():
    for issuer in _acme_issuers():
        email = issuer["spec"]["acme"].get("email")
        if email is None:
            continue
        reason = _rejected_reason(email)
        assert reason is None, (
            f"ClusterIssuer {issuer['metadata']['name']} email {email!r} {reason}; Let's Encrypt "
            "refuses it and the issuer stays Degraded. Use a real address or drop the field."
        )


def test_rejected_reason_catches_the_addresses_that_shipped():
    # Domains rather than addresses below, so the self-test names no inbox.
    assert _rejected_reason("platform-admin@example.com")
    assert _rejected_reason("REPLACE_WITH_EMAIL")
    assert _domain_reason("mail.example.org")
    assert _domain_reason("cluster.test")
    assert _domain_reason("kubernetes.io") is None
