---
name: insecure-deserialization
description: "Find and exploit insecure deserialization in PHP, Java, Python, and Ruby: identify serialized data, modify attributes/types, exploit magic methods, build/use gadget chains (ysoserial, PHPGGC), PHAR deserialization, and prevention."
---

# Insecure deserialization

Insecure deserialization occurs when user-controllable serialized data is
deserialized into objects. Attackers can modify object state, inject arbitrary
classes, and trigger magic methods/gadget chains, often leading to RCE.

Related skills: `information-disclosure`, `file-upload`, `os-command-injection`.

## 1. Identify serialized data

Look in cookies, hidden fields, JWTs/claims, APIs, session stores, headers, and
file uploads.

- **PHP**: human-readable string format
  ```text
  O:4:"User":2:{s:4:"name":s:6:"carlos";s:10:"isLoggedIn":b:0;}
  ```
  Look for `unserialize()` in source code.
- **Java**: binary format; serialized objects start with hex `ac ed` or Base64
  `rO0`. Look for `ObjectInputStream.readObject()`.
- **Python**: pickle (`pickle.loads`, `__reduce__`); Base64/binary markers.
- **Ruby**: Marshal (`Marshal.load`); magic bytes.
- Other languages: .NET (`BinaryFormatter`), Node.js serialization packages.

If source is available, search for deserialization sinks and magic methods.

## 2. Simple manipulation

### Modify attribute values

If a serialized object is used for session/privilege state (e.g. `isAdmin`,
`username`, `role`), edit the value while preserving valid serialization and
resubmit. Update length indicators in PHP/Python/Ruby if changing string
lengths.

Example PHP:
```text
O:4:"User":2:{s:8:"username";s:6:"carlos";s:7:"isAdmin";b:0;}
```
Change `b:0` to `b:1`.

### Modify data types

Type juggling can bypass comparisons, especially PHP 7.x loose `==`:

```text
password = 0  (integer)  vs  "non-numeric-string" -> true in PHP <=7
```

Change serialized string to integer `i:0;` and preserve syntax; PHP 8+ changed
string/int comparison behavior. Also try arrays/objects where strings are
expected, `null`, booleans, or different numeric values.

### Abuse application functionality

Even without magic methods, the application may use deserialized attributes in
dangerous operations (file delete, path, URL fetch, SQL, command). Supply
unexpected values to reach those operations.

## 3. Magic methods and gadget chains

Magic methods invoked automatically during deserialization include:

- PHP: `__wakeup()`, `__destruct()`, `__toString()`, `__call()`, `__invoke()`
- Java: `readObject()`, `readResolve()`
- Python: `__reduce__`, `__setstate__`

A **gadget** is existing app/library code that performs a useful action with
attacker-controlled data. A **gadget chain** links a kick-off magic method to a
dangerous sink (RCE/file read/SSRF).

1. Search source for classes with deserialization magic methods.
2. Follow methods they call, tracking controllable properties, until a sink.
3. Create a serialized object with the right class/properties (write a small
   script in the target language to serialize it rather than editing binary by
   hand).

### Pre-built gadgets

- **Java**: `ysoserial` (Apache Commons Collections, etc.; `URLDNS` for
  detection — triggers DNS lookup; `JRMPClient` for TCP detection).
  On Java 16+, add required `--add-opens` flags.
- **PHP**: `PHPGGC` (PHP Generic Gadget Chains) for frameworks/libraries.
- **Ruby/Python**: search for documented gadget chains for known frameworks;
  adapt manually.
- Tools like Hackvertor help edit serialized data and adjust offsets.

### Injecting arbitrary object types

Deserializers generally do not check the class matches what the app expects.
You can instantiate any serializable class on the classpath/loaded code. Use
classes with dangerous magic methods even if the application never uses them
directly.

### PHAR deserialization (PHP)

PHP `phar://` stream metadata is deserialized when filesystem functions operate
on it. If you can upload a PHAR/polyglot file and pass a `phar://` URL into
`file_exists()`, `fopen()`, `include()`, etc., magic methods (`__wakeup`,
`__destruct`) execute. This can be a deserialization sink even with no explicit
`unserialize()` call.

### Memory corruption

When no gadget chain exists, deserialization libraries may have memory
corruption vulnerabilities. Keep this as a last resort; use public research
only within authorized scope.

## 4. Verification

Prove deserialization occurs using a benign detection gadget (DNS/TCP/OAST) or
a harmless action, then demonstrate controlled file read/RCE with encourage
minimal impact. Avoid destructive payloads.

## 5. Prevention

- Avoid deserializing untrusted input entirely; use data-only formats (JSON)
  with strict schemas.
- If deserialization is required, verify integrity (digital signature/HMAC)
  **before** deserializing; do not rely on checks after deserialization.
- Avoid generic/native deserializers that restore arbitrary classes; implement
  class-specific serialization and allowlist types.
- Keep libraries/frameworks patched; but remember gadget chains are a symptom —
  the core fix is not deserializing untrusted data.
- Run with least privilege/sandbox to limit gadget impact.
