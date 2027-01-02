# How ProtonBound is tested

[![Tests](https://github.com/dazzle-blip/code-protonbound/actions/workflows/ci.yml/badge.svg)](https://github.com/dazzle-blip/code-protonbound/actions/workflows/ci.yml)

This page links each promise to the tests behind it, so you can check them yourself. It also says
[what is not tested](#what-is-not-tested).

Tests show that the code does what they check. They do not prove that it is secure. They were written by the
project itself, and **nobody independent has reviewed ProtonBound's security**.

## Promises and their tests

| Promise | What the tests do | Where |
|---|---|---|
| The AI sees only the folders you list | Put private mail in other folders, then try to list, search for and open it | [Mail server](../tests/test_mail_server.py), [scope](../tests/test_scope.py) |
| Star, address and date limits hold | Try to reach emails outside each limit, including ones you have since unstarred | [Changing mail](../tests/test_changing_mail.py), [scope](../tests/test_scope.py), [dates](../tests/test_date_scope.py) |
| Only the tools you list exist | Compare the tools offered with the list, and with none listed | [Tools](../tests/test_tool_surface.py) |
| It cannot send unless you allow it | Look for the send tool with sending off, and try to call it | [Tools](../tests/test_tool_surface.py), [mail server](../tests/test_mail_server.py) |
| Deleting `smtp.py` removes sending | Delete it from a copy, turn sending on, and try to send | [Deleted file](../tests/test_deleted_smtp.py) |
| `send_to` limits who it can send to | Add one unlisted person to To, Cc or Bcc, and try lookalike domains | [Recipients](../tests/test_send_to.py) |
| The password goes only to your Bridge | Connect to a server with another certificate, or none | [Certificates](../tests/test_remote_bridge.py), [mail server](../tests/test_mail_server.py) |
| Reading does not mark mail as read | Read an email, then check it on the server | [Mail server](../tests/test_mail_server.py) |
| Text from senders is marked as untrusted | Put instructions, forged markers and line breaks in the fields a sender controls | [Untrusted fields](../tests/test_untrusted_fields.py), [encoded headers](../tests/test_encoded_headers.py) |
| Common hidden text is removed | Hide text in many ways, and check that visible text stays | [Hidden text](../tests/test_hidden_text.py) |
| Move-only folders are never opened | Record every folder opened while filing mail into one | [Changing mail](../tests/test_changing_mail.py) |
| Attached files come only from allowed folders | Try `..`, links and network paths | [Local files](../tests/test_local_attachments.py) |
| The log never holds what your mail says | Put a marker word in an email's address, subject, text and file name, and in what the AI asks for, then look for it in the log | [Audit log](../tests/test_audit.py) |

## Four kinds of test

**1. Against a stand-in for Bridge.** Most tests use one, because it can be made to fail on purpose. It behaves
as we believe Bridge does, so it can share our mistakes.

**2. Against a mail server we didn't write.** ProtonBound is started as an AI app starts it and connected to
[pymap](https://github.com/icgood/pymap), which holds invented mail.

**3. Against real Proton Mail Bridge.** [A script](../tests/mail_server/bridge_check.py) uses two empty folders and
invented emails. GitHub cannot run this one, because it needs a Proton account. It has passed on Windows.

**4. With bugs planted on purpose.** Passing tests mean little if they would pass with the protection gone.
[This script](../tests/planted_bugs.py) breaks one protection at a time in a copy, such as the folder limit or
the certificate check, and reports any bug that the tests miss.

GitHub runs the first two on Windows, macOS and Linux for every change to `main`.

## What is not tested

- **Whether an AI can be tricked.** No test uses a real AI. ProtonBound limits what a tricked one can do through
  it, and cannot stop it from being tricked.
- **Sending through real Bridge.** The sending code is tested only against a stand-in.
- **Real Bridge on macOS or Linux**, or after each Bridge update.
- **Labels, and filing several emails at once, on real Bridge.**
- **Every way of hiding text.** Only the known ways listed in the tests.
- **Random malformed emails.** Only ones we thought of.
- **Other programs on your computer**, and Bridge itself. See
  [what ProtonBound does not protect against](../SECURITY_MODEL.md#what-it-does-not-protect-against).

## Run them yourself

You need neither Bridge nor a Proton account for these:

```bash
git clone https://github.com/dazzle-blip/code-protonbound.git
cd code-protonbound
uv sync
uv run pytest
```

To plant the bugs, which takes several minutes:

```bash
uv run python tests/planted_bugs.py
```

[Development](development.md#run-the-tests) explains how to run the tests against pymap and your own Bridge.

Found something they miss? [Report it privately](../SECURITY.md).
