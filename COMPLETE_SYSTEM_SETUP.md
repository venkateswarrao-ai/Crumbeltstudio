# 🍪 Crumbelt Complete System - Setup Guide

## System Overview

```
Customer sends WhatsApp
        ↓
System receives via webhook
        ↓
Claude AI parses order
        ↓
Shows preview to you
        ↓
You approve in WhatsApp
        ↓
Order created in Shopify
        ↓
(Later) You mark as invoiced
        ↓
Bill auto-generated
        ↓
Bill sent to customer via WhatsApp
```

---

## Prerequisites

You'll need:
- ✅ Shopify Store (Standard plan or higher)
- ✅ WhatsApp Business Account
- ✅ Meta Business Account with Developer access
- ✅ Anthropic API Key (Claude AI)
- ✅ Python 3.8+
- ✅ Node.js 16+

---

## Step 1: Get All Credentials

### 1.1 Shopify Credentials

**Already have these from before:**
```
SHOPIFY_STORE_URL = crumbeltstudio.myshopify.com
SHOPIFY_ACCESS_TOKEN = shpat_xxxxx...
```

If you don't have them, follow SHOPIFY_SETUP_GUIDE.md

### 1.2 WhatsApp Credentials

**You need:**
```
WHATSAPP_BUSINESS_ACCOUNT_ID = 123456789012345
WHATSAPP_PHONE_NUMBER_ID = 987654321098765
WHATSAPP_ACCESS_TOKEN = EAABs...your_token...
```

If you don't have them, follow the original SETUP_GUIDE.md WhatsApp section.

### 1.3 Claude API Key (NEW! ⭐)

Claude AI is used to parse natural language orders.

**Get it:**
1. Go to https://console.anthropic.com
2. Sign up or log in
3. Click **"API Keys"** in left sidebar
4. Click **"Create Key"**
5. Name it: `Crumbelt Bill System`
6. Copy the key (starts with `sk-ant-`)
7. Save it safely

**Your key:**
```
ANTHROPIC_API_KEY = sk-ant-xxxxxxxxxxxxx
```

### 1.4 WhatsApp Webhook Verify Token (NEW!)

You can create your own secure token:

**Generate one:**
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Or use the default:
```
WHATSAPP_WEBHOOK_VERIFY_TOKEN = crumbelt_webhook_token_12345
```

---

## Step 2: Create Environment File

Create `.env` in your project root:

```env
# Shopify
SHOPIFY_STORE_URL=crumbeltstudio.myshopify.com
SHOPIFY_ACCESS_TOKEN=shpat_xxxxxxxxxxxxx

# WhatsApp
WHATSAPP_BUSINESS_ACCOUNT_ID=123456789012345
WHATSAPP_PHONE_NUMBER_ID=987654321098765
WHATSAPP_ACCESS_TOKEN=EAABs...your_token...
WHATSAPP_WEBHOOK_VERIFY_TOKEN=crumbelt_webhook_token_12345

# Claude AI (NEW)
ANTHROPIC_API_KEY=sk-ant-xxxxxxxxxxxxx

# Flask (Optional)
FLASK_ENV=development
FLASK_DEBUG=True
```

**CRITICAL:** Add `.env` to `.gitignore`!

```bash
echo ".env" >> .gitignore
```

---

## Step 3: Install Dependencies

### Update requirements.txt

```bash
pip install Flask==2.3.0
pip install Flask-CORS==4.0.0
pip install ReportLab==4.0.7
pip install requests==2.31.0
pip install anthropic==0.7.0
pip install python-dotenv==1.0.0
```

Or use the updated requirements.txt:

```
Flask==2.3.0
Flask-CORS==4.0.0
ReportLab==4.0.7
requests==2.31.0
anthropic==0.7.0
python-dotenv==1.0.0
gunicorn==21.2.0
Werkzeug==2.3.0
```

### Install Node packages

```bash
cd crumbelt-frontend
npm install lucide-react
```

---

## Step 4: Replace Files

```bash
# Backup old versions
cp crumbelt_backend.py crumbelt_backend.backup.py
cp crumbelt-frontend/src/App.js crumbelt-frontend/src/App.backup.js

# Install new versions
cp crumbelt_complete_backend.py crumbelt_backend.py
cp crumbelt_complete_frontend.jsx crumbelt-frontend/src/App.js
```

---

## Step 5: Configure WhatsApp Webhook

This is CRITICAL for receiving customer messages!

### 5.1 Get Your Public URL

Since you're developing locally, you need a public URL to receive webhooks.

**Option A: Use ngrok (Easiest)**

```bash
# Download ngrok from https://ngrok.com/download
# Or if you have homebrew:
brew install ngrok

# Start ngrok
ngrok http 5000
```

You'll get a URL like: `https://abc123.ngrok.io`

**Option B: Deploy to cloud** (Heroku, Railway, etc.)

For production, deploy to a cloud server with a real domain.

### 5.2 Set Up Webhook in Meta

1. Go to https://developers.facebook.com
2. Select your app
3. Go to **WhatsApp > Configuration**
4. Scroll to **Webhooks** section
5. Click **Edit Subscriptions** or **Setup Webhook**
6. Fill in:
   - **Callback URL**: `https://your-url.ngrok.io/api/whatsapp-webhook`
   - **Verify Token**: `crumbelt_webhook_token_12345` (or your custom token)
7. Click **Verify and Save**
8. Subscribe to `messages` webhook event
9. Click **Save**

### 5.3 Verify Setup

Test the webhook:

```bash
curl "http://localhost:5000/api/whatsapp-webhook?hub.mode=subscribe&hub.verify_token=crumbelt_webhook_token_12345&hub.challenge=12345"
```

Should return: `12345`

---

## Step 6: Run the System

### Terminal 1: Backend

```bash
python crumbelt_backend.py
```

You should see:
```
🍪 Crumbelt Complete System - Backend
============================================================
WhatsApp configured: True
Shopify configured: True
Claude API configured: True
============================================================
WhatsApp webhook verify token: crumbelt_webhook_token_12345
============================================================
Running on http://0.0.0.0:5000
```

### Terminal 2: Frontend

```bash
cd crumbelt-frontend
npm start
```

Opens at http://localhost:3000

---

## Step 7: Test Everything

### Test 1: WhatsApp Order Parsing

Send a message to your WhatsApp Business number:
```
Send me 2 raagi cookies and 1 chocolate
```

You should:
1. ✅ Get a reply with parsed items
2. ✅ See order in dashboard (http://localhost:3000)
3. ✅ Be asked to confirm

Reply with: `yes` or `confirm`

You should:
1. ✅ Order created in Shopify
2. ✅ Get confirmation message

### Test 2: Generate Bill

1. Go to dashboard → "Ready for Bill" tab
2. Click **"Generate Bill & Send to WhatsApp"**
3. ✅ Bill PDF generated
4. ✅ Bill sent to customer via WhatsApp

### Test 3: Check Shopify

1. Go to your Shopify Admin
2. Go to **Orders**
3. ✅ See new order with customer phone
4. ✅ See bill details in order notes

---

## How to Use - Step by Step

### For You (Shop Owner)

**Workflow:**
1. Turn on dashboard at http://localhost:3000
2. Wait for WhatsApp orders
3. See pending orders in "Pending Approval" tab
4. Review parsed items
5. Click **"Approve & Create Order"**
6. ✅ Order appears in Shopify
7. In Shopify, invoice the order
8. Go to dashboard → "Ready for Bill" tab
9. Click **"Generate Bill & Send to WhatsApp"**
10. ✅ Bill sent to customer

### For Customers

**Workflow:**
1. Open WhatsApp chat with you
2. Send message: `Send me 2 raagi cookies and 1 chocolate`
3. Get reply: Preview of their order
4. Reply: `yes` to confirm
5. ✅ Order created
6. Later get bill via WhatsApp
7. ✅ Complete!

---

## Understanding Claude AI Order Parsing

Claude AI reads the customer message and understands:

**Examples it handles:**
```
✅ "Send me 2 raagi almond cookies"
✅ "2x raagi and 1 chocolate"
✅ "Can I get 1 raagi, 1 choco, 2 mixed"
✅ "Two of the almond ones please"
✅ "3 cookies" (with guessing)
❌ "some cookies" (too vague - asks for clarification)
```

**Smart matching:**
- "raagi" = "Raagi Almond Cookies"
- "chocolate" = "Chocolate Cookies"
- "mixed" = "Mixed Cookie Box"
- "2x" = quantity 2
- "pair" = quantity 2

**If uncertain:**
Shows confidence score: "Confidence: 85%"

If too low: Asks customer to rephrase

---

## Database Files

System creates these files:

```
crumbelt_orders.db          # SQLite database with orders
generated_bills/            # Folder with bill PDFs
crumbelt_orders.db-journal  # Database journal (auto-created)
```

**To reset everything:**
```bash
rm crumbelt_orders.db
rm crumbelt_orders.db-journal
rm -rf generated_bills/
```

---

## Troubleshooting

### "WhatsApp webhook not working"

**Check:**
1. ✅ ngrok is running: `ngrok http 5000`
2. ✅ URL is updated in Meta Dashboard
3. ✅ Verify token matches
4. ✅ Backend is running on port 5000

**Test webhook:**
```bash
curl "http://localhost:5000/api/whatsapp-webhook?hub.mode=subscribe&hub.verify_token=crumbelt_webhook_token_12345&hub.challenge=test123"
```

Should return: `test123`

### "Claude API key not working"

**Check:**
1. ✅ Key starts with `sk-ant-`
2. ✅ Key is in `.env` file
3. ✅ `.env` is in project root
4. ✅ Backend restarted after adding `.env`

**Test:**
```bash
curl http://localhost:5000/api/health
```

Should show: `"claude": true`

### "Orders not creating in Shopify"

**Check:**
1. ✅ Shopify credentials are correct
2. ✅ Products exist in Shopify
3. ✅ API scopes enabled (read_orders, write_orders, etc.)
4. ✅ Access token not expired

### "Claude doesn't understand the order"

**Why:**
- Message too vague: "some cookies"
- Product name not recognized
- Quantity unclear

**Solution:**
- Ask customer to be more specific
- Add product variations to Shopify
- Train Claude with examples

### "Bill not sending to WhatsApp"

**Check:**
1. ✅ WhatsApp API token is valid
2. ✅ Phone number has country code: `919876543210`
3. ✅ Customer has WhatsApp activated

---

## Production Deployment

When ready for production:

### Deploy Backend

**Option 1: Heroku**
```bash
heroku create crumbelt-bill-system
git push heroku main
heroku config:set SHOPIFY_ACCESS_TOKEN=...
```

**Option 2: Railway**
```bash
railway link
railway up
```

### Deploy Frontend

**Option 1: Vercel**
```bash
npm run build
vercel
```

**Option 2: Netlify**
```bash
npm run build
netlify deploy --prod --dir=build
```

### Update Webhook URL

In Meta Dashboard:
```
https://crumbelt-bill-system.herokuapp.com/api/whatsapp-webhook
```

---

## Security Checklist

✅ `.env` in `.gitignore`
✅ Never commit `.env` to git
✅ Rotate tokens regularly
✅ Use strong verify token
✅ HTTPS for all URLs
✅ Validate webhook signature
✅ Rate limit API calls

---

## Support

### Docs
- Claude AI: https://docs.anthropic.com
- Shopify API: https://shopify.dev
- WhatsApp API: https://developers.facebook.com/docs/whatsapp

### Issues

**Check logs:**
```bash
# Backend logs (Terminal 1)
# Frontend logs (Terminal 2 - npm)
```

**Debug mode:**
```env
FLASK_DEBUG=True
```

---

## Next Steps

1. ✅ Install dependencies
2. ✅ Create `.env` file with all credentials
3. ✅ Set up WhatsApp webhook with ngrok
4. ✅ Run both servers
5. ✅ Send test WhatsApp message
6. ✅ Approve order in dashboard
7. ✅ Generate bill
8. ✅ Celebrate! 🎉

---

**You're ready to go! Start with Step 1 and follow sequentially.** 🍪🛍️💬

Made with ❤️ for Crumbelt Studio & Co.
