# Authentication & security (Phase 3)

| Concern | Decision |
|---|---|
| Password storage | Argon2id (argon2-cffi defaults); hashes upgraded transparently on login if parameters change |
| Password policy | 10-128 chars, at least one letter and one number |
| Session | Signed JWT (HS256, algorithm pinned) in an **httpOnly, SameSite=Lax** cookie; never in localStorage, so page scripts cannot read it |
| Session invalidation | `users.token_version` is embedded in the token; a password change bumps it and signs out every other session |
| Account enumeration | Unknown email and wrong password return the same 401, and unknown emails still run a hash verification so timing matches |
| Brute force | 5 failed logins per IP+email per 15 minutes -> 429 (in-memory, per process) |
| CSRF | SameSite=Lax cookie + JSON-only bodies + rejection of writes whose `Origin` header is not in `CORS_ORIGINS` |
| Authorization | Farm-scoped routes use `current_farm`; ids are never accepted from the client, and ownership is also enforced in SQL |
| Secrets | Environment only. The server refuses to start with a missing/short `JWT_SECRET` or a stale database schema |
| Errors | One shape `{error:{code,message,details}}`; validation errors are field-level and human-readable; DB outage -> 503 |

## Endpoints
| Method | Path | Notes |
|---|---|---|
| POST | /api/auth/register | 201; 409 `email_taken`; 422 field errors |
| POST | /api/auth/login | 401 `invalid_credentials`; 429 `too_many_attempts` |
| POST | /api/auth/logout | 204 |
| GET | /api/auth/me | 401 `not_authenticated` |
| POST | /api/auth/password | 204; 400 `wrong_password`; signs out other sessions |
| GET | /api/farm/options | allowed values for the profile form |
| GET | /api/farm | `{profile|null, completeness:{pct, items, missing[unlocks]}}` |
| PUT | /api/farm | create/partial update; only sent fields change; `null` clears; 422 if name missing on create |

## Known limitations
- Stateless JWTs cannot be revoked individually before expiry (12 h default); password change is the revocation mechanism.
- The login throttle is per process; a multi-instance deployment needs a shared store.
- Set `COOKIE_SECURE=true` behind HTTPS in production.
