# Architecture Pass 8A · Cross-device interoperability

**Proposed for architectural approval.** An authoritative JarvOS installation may expose one explicitly approved read-only projection to an explicitly paired companion. Interoperability is off by default. The first synthetic slice uses a single allowlisted, non-sensitive projection in one context. Existing event, ontology, raw record, audit, and governance stores are outside that slice. The owner can disable interoperability and retain canonical local functions. [Constitution](../../Constitution.md), [Manifesto](../../Manifesto.md), [Pass 7 synthetic reference](MICROKERNEL_VERIFICATION.md)

## Authority and boundaries

| Component | Responsibility |
| --- | --- |
| Authority installation | Owns enrollment, lifecycle, consent, source revisions, privacy disposition, keys for authority identity, and the canonical audit journal. It is the only writer of authoritative data and decisions. |
| Projection service | Under a reviewed registration, consults canonical authority for each release and emits an allowlisted view of one context. Applies retention and suppression before deriving visible metadata. It can be withdrawn independently. |
| Companion | Holds its own device key and an encrypted, disposable projection cache. Authenticates the pinned authority and proves possession of its paired key. Companion authentication provides device identity only. The device has no owner, system, executor, or governance role. |
| Transport adapter | Delivers bounded messages between named endpoints. A connection, device name, network proximity, account identity, and platform pairing metadata carry no JarvOS authority. |

Owner pairing and grant issuance are separate explicit local decisions. A grant names one device generation, one context, one projection and version, purpose, allowed scope, expiry and retention. Existing operational permissions and receipts never propagate to a companion. A companion may request an approved projection read or acknowledge a local cache disposition when separately authenticated for that purpose. The protocol has no peer-to-peer link, general dispatcher, lifecycle command, data write, or authority transfer. [Device trust contracts](DEVICE_TRUST_CONTRACTS.md), [Synchronization design](SYNCHRONIZATION_DESIGN.md)

## Context, Sanctuary and availability

A context is selected in the owner ceremony and resolved from canonical grant evidence on the authority. Companion labels and selections have no authority. Each local cache, cursor, key scope and cleanup obligation is bound to one installation, device generation and context. An initial companion holds one approved context. Any later multi-context proposal needs separate review and must keep approvals, presentation and local storage isolated. Cross-context search, merged counts, shared caches and transfer of cached data are excluded.

The initial user experience is a foreground pull. It creates no notifications, background sync, or ambient discovery. Apply the current canonical Sanctuary decision at release. When Sanctuary withholds the view or freshness cannot be proved, the companion hides protected content and presents a neutral local status. Canonical audit, receipt withdrawal, system revocation and eligible local deletion stay within their existing authority and availability boundaries. They do not wait for a companion or its transport. [Enforcement specification](ENFORCEMENT_SPECIFICATION.md)

## Transport contract

The logical transport is platform-independent and carries only explicitly typed exchanges. A future adapter can use a directly connected or owner-selected local channel. The owner chooses the endpoint explicitly. The design requires no central account, relay, cloud key service or internet discovery.

| Interface | Contract |
| --- | --- |
| Pairing exchange | Bounded offer and response over an owner-selected path. Bind the exchange to presented keys, protocol version and one-time ceremony. Commit through local owner approval only. |
| Authenticated projection session | Mutually authenticate the paired endpoints and protect message integrity and confidentiality with a reviewed secure-channel implementation. Bind each fixed message to the session and fresh request; cap framing, in-flight work, sizes and time. Cancel on disconnect or deadline. |
| Cleanup exchange | Separately authenticated, narrowly scoped deny-only channel for a registered device generation. It carries signed cleanup directives and optional acknowledgments, with no content or grant authority. |
| Platform adapters | Provide device-key custody, secure channel, monotonic time, verified owner presence where applicable, and cache protection through explicit interfaces. Capability gaps refuse the affected feature. |

Use an exact reviewed protocol version and allowlisted message types. Reject unknown or unsupported types or versions, ambiguous negotiation, unsolicited endpoints and excess input. Transport error and refusal responses expose minimal information. Retry through explicit user action and current verification. Authorization, canonical audit and cleanup policy belong to the owning services.

## Canonical audit and privacy

Before protected release, canonical governance verifies current owner-defined scope, lifecycle, consent, retention, privacy and freshness, then commits an audit decision bound to the exact release. A failed mandatory audit withholds the response. Where an audit append is unavailable for a refusal, withhold protected data and report only a bounded local failure. Canonical records capture pairing and grant decisions, deny-only changes, releases, cleanup dispositions and uncertainty through a reviewed schema. Record only minimized pseudonymous references, revisions, policy outcomes and correlation. Exclude payloads, plaintext credentials, raw keys, context names and routing details. Preserve local owner inspection and applicable retention and deletion rights. Operational sync cannot expose the canonical audit journal or bypass its policies.

Owner-visible cleanup status distinguishes canonical suppression, local companion acknowledgment, verified disposition where supported, and outstanding or unreachable copies. A committed canonical revocation closes new releases regardless of cleanup progress. Loss or compromise can leave data already viewed or copied beyond JarvOS control. [Synchronization design](SYNCHRONIZATION_DESIGN.md)
