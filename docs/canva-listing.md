# Canva listing — copy-paste pack

Everything the Developer Portal asks for, written out. Fill the bracketed values
before submitting.

Live URLs:

- App: https://khmercv-volunteer-app.vercel.app
- Privacy policy: https://khmercv-volunteer-app.vercel.app/privacy
- Icon (1024×1024): https://khmercv-volunteer-app.vercel.app/canva-icon.png
- Redirect URL (already registered): https://khmercv-volunteer-api.vercel.app/api/canva/callback

---

## App listing details

**App name**

```
KhmerCV AI
```

**Short description (≤ 80 characters)**

```
Turn a volunteer's Khmer details into a reviewed English CV, then edit it in Canva.
```

**Long description**

```
KhmerCV AI is a CV builder for HRCC volunteers in Cambodia. A volunteer's details
arrive as one row of a Khmer spreadsheet; the app turns that row into a structured
English CV, keeps every generated line as "needs review" until a person approves it,
and prints or exports the finished CV.

Canva is the last step, not the first: when the user presses "Edit in Canva", the app
imports that single CV as a new Canva design so the layout can be finished by hand.
Nothing else in the user's Canva account is read, changed or listed.
```

**Category** — Productivity (or Business, if offered).

**Languages** — English, Khmer.

---

## Behavior

```
The app does exactly one Canva action, and only when the user asks for it: it imports
one generated PowerPoint file as a new design, on behalf of the signed-in user. The
design is created fresh each time; existing designs are never opened, edited or
deleted, and no background or scheduled activity runs. The import is triggered from
the CV's export dialog by a button labelled "Edit in Canva".
```

---

## Security information

```
- OAuth 2.0 authorization code flow with PKCE, server-side.
- The client secret never reaches the browser; the access and refresh tokens are
  stored on our server against the signed-in account and refreshed before each
  import.
- All Canva requests are made server-to-server over TLS.
- The only data sent to Canva is the PowerPoint file of the CV the user chose to
  import: name, position, contact details, work history, education, short courses,
  languages and references. No password, no account list, no other CV.
- Canva tokens can be revoked at any time from the user's Canva account settings.
```

---

## Testing instructions

Replace the two bracketed values with a test account you create in **Users**
(role: user). Reviewers cannot sign up themselves.

```
1. Open https://khmercv-volunteer-app.vercel.app and sign in with
   [TEST_EMAIL] / [TEST_PASSWORD].
2. Open any CV from "My CVs" (a fictional demo CV is available if the list is empty).
3. Press "Export CV", then press "Edit in Canva".
4. The first press opens Canva's consent screen. Approve it and return to the app.
5. Press "Edit in Canva" again. A new Canva design opens with the CV laid out on one
   A4 page; the Layers panel shows the name, section headings, each job and each
   course as separate, editable text boxes.
Expected result: an editable one-page CV design. No existing design is modified.
```

---

## Links

| Field | Value |
|---|---|
| Privacy policy | `https://khmercv-volunteer-app.vercel.app/privacy` |
| Support / contact | `mailto:sengthay32@gmail.com` |
| Terms (optional) | reuse the privacy URL if the portal requires one |

---

## Media

| Asset | What to use |
|---|---|
| App icon | `https://khmercv-volunteer-app.vercel.app/canva-icon.png` (1024×1024) |
| Screenshot 1 | the Export dialog, showing **Edit in Canva** |
| Screenshot 2 | the imported CV open in Canva, Layers panel visible |
| Demo video | optional; 30 s of steps 3–5 above is enough |

---

## Before pressing Submit

- [ ] Redirect URL saved under **Outside Canva → Configuration → Redirect URLs**
- [ ] Scopes saved: `design:content:write`, `asset:write`
- [ ] Test account created and the two placeholders replaced
- [ ] Privacy page reachable in a private window
- [ ] One real run from a second Canva account, using the test login
