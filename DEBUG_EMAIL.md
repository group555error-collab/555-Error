# Firebase Email Verification Troubleshooting Guide

## 🔍 Quick Diagnostic Checklist

### Step 1: Check Browser Console (F12)
1. Open your site: https://rsu-link-863ed.web.app
2. Press **F12** to open Developer Tools
3. Go to **Console** tab
4. Create a new account
5. **Look for messages starting with ✓ or ✗**
   - ✓ `Verification email sent successfully to: ...` = Email sent OK
   - ✗ `Verification email failed: ...` = Email delivery issue

### Step 2: Check Gmail Spam Folder
1. Go to Gmail at `https://mail.google.com`
2. Click **All Mail** or **Spam** folder
3. Search for: `from:firebaseapp.com` or `from:rsu-link`
4. **If found in Spam**: Mark as "Not Spam" to train the filter

### Step 3: Verify Firebase Console Configuration

#### A. Check Authorized Domains
1. Go to **Firebase Console** → **Authentication** → **Settings**
2. Scroll to **Authorized domains**
3. **Must include**:
   - `rsu-link-863ed.web.app` ✅
   - `localhost` (for local testing)
4. If missing, click **Add domain** and add them

#### B. Check Email Templates
1. Go to **Firebase Console** → **Authentication** → **Templates**
2. Find **"Email address verification"** template
3. Ensure it's **ENABLED** (toggle is ON)
4. Check the **"Public-facing name"** (under customize sender):
   - Should NOT be empty or a long number like `962250708847`
   - Should be something like: `RSU Link` or `Rangsit University`
5. If empty, click the pencil icon and set a proper name

### Step 4: Test Email Sending

#### Option A: Test directly in Firebase Console
1. Go to **Authentication** → **Templates** → **Email verification**
2. Click the **arrow** next to **"Email verification"** (not the pencil)
3. Choose **Send test email**
4. Enter your test email (e.g., your.email@gmail.com)
5. Check if you receive it within 5 seconds

#### Option B: Check for Rate Limiting
- If you get error: `auth/too-many-requests`
- Wait 1 hour, then try again
- Firebase blocks requests after ~5 attempts in a short time

### Step 5: Check Firestore/Database if User Was Created
1. Firebase Console → **Firestore Database**
2. Look for collection: **users**
3. Find your email address
4. Check that `emailVerified: false` is set initially

---

## 🆘 Common Issues & Fixes

| Issue | Cause | Fix |
|-------|-------|-----|
| **Email in Spam** | Gmail filters Firebase emails | Mark "Not Spam" + whitelist `firebaseapp.com` |
| **No Email Received** | Domain not authorized | Go to Auth → Settings → Add `rsu-link-863ed.web.app` to authorized domains |
| **404 Link in Email** | Wrong action URL | We've set it to `https://rsu-link-863ed.web.app` — verify it's correct |
| **Template Disabled** | Email template is OFF | Auth → Templates → Enable "Email address verification" |
| **"Too Many Requests"** | Rate limited | Wait 1 hour, then retry |
| **Generic Error in UI** | Check browser console | Press F12, look for error messages with `✗` |

---

## 🏗️ Advanced Fix: Enable SMTP (Production Recommended)

If emails still aren't delivering after all checks:

1. Firebase Console → **Authentication** → **Templates**
2. Click **pencil icon** on **Email verification** template
3. Look for **"Customize domain"** button
4. Enable **Custom SMTP** and connect your own email server
   - Services like **SendGrid**, **Postmark**, or **Mailgun** work great
   - This significantly improves email deliverability

---

## 📱 Testing Steps

1. **Sign up** with test email (e.g., `testuser@rsu.ac.th`)
2. **Open browser console** (F12)
3. **Look for the ✓ or ✗ message**
4. **Check email inbox** (and spam folder)
5. **Report the ✗ error code** if no email received

---

**Need Help?** Share:
- Browser console error messages (F12 → Console tab)
- Screenshot of Firebase Auth → Settings → Authorized Domains
- Whether the test email in Firebase Templates worked
