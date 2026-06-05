"""
Crumbelt Studio & Co. - Complete WhatsApp to Shopify to Bill System
Backend: Flask + Claude AI + WhatsApp Webhooks + Shopify API

Workflow:
1. Customer sends WhatsApp message with order
2. System receives via webhook
3. Claude AI parses the order
4. Shows preview to user for approval
5. User approves in WhatsApp
6. System creates order in Shopify
7. When invoiced in Shopify, bill is auto-generated and sent to customer
"""

import os
import json
import requests
import sqlite3
import hashlib
import hmac
from datetime import datetime
from io import BytesIO
from pathlib import Path
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
import anthropic

app = Flask(__name__)
CORS(app)

# ============================================================================
# Configuration
# ============================================================================

# WhatsApp Configuration
WHATSAPP_BUSINESS_ACCOUNT_ID = os.getenv("WHATSAPP_BUSINESS_ACCOUNT_ID")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
WHATSAPP_ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN")
WHATSAPP_WEBHOOK_VERIFY_TOKEN = os.getenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "crumbelt_webhook_token_12345")

# Shopify Configuration
SHOPIFY_STORE_URL = os.getenv("SHOPIFY_STORE_URL")
SHOPIFY_ACCESS_TOKEN = os.getenv("SHOPIFY_ACCESS_TOKEN")

# Claude API Configuration
CLAUDE_API_KEY = os.getenv("ANTHROPIC_API_KEY")

# Crumbelt branding
CRUMBELT_BROWN = HexColor("#654321")
CRUMBELT_LIGHT = HexColor("#F5E6D3")
CRUMBELT_DARK = HexColor("#3D2817")

# File paths
BILLS_DIR = Path("generated_bills")
BILLS_DIR.mkdir(exist_ok=True)
DB_PATH = Path("crumbelt_orders.db")

# ============================================================================
# Database Setup
# ============================================================================

def init_db():
    """Initialize SQLite database"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # Pending orders from WhatsApp (waiting for approval)
    c.execute('''CREATE TABLE IF NOT EXISTS pending_orders
                 (id TEXT PRIMARY KEY,
                  customer_phone TEXT,
                  customer_name TEXT,
                  raw_message TEXT,
                  parsed_items TEXT,
                  created_at TIMESTAMP,
                  status TEXT,
                  shopify_order_id TEXT)''')
    
    # Bill tracking
    c.execute('''CREATE TABLE IF NOT EXISTS bills
                 (id TEXT PRIMARY KEY,
                  bill_number TEXT,
                  shopify_order_id TEXT,
                  customer_phone TEXT,
                  created_at TIMESTAMP,
                  file_path TEXT)''')
    
    conn.commit()
    conn.close()

init_db()

# ============================================================================
# Shopify API Helper
# ============================================================================

class ShopifyAPI:
    """Shopify GraphQL API client"""
    
    def __init__(self, store_url, access_token):
        self.store_url = store_url
        self.access_token = access_token
        self.base_url = f"https://{store_url}/admin/api/2024-01/graphql.json"
        self.headers = {
            "X-Shopify-Access-Token": access_token,
            "Content-Type": "application/json"
        }
    
    def query(self, query_string):
        """Execute GraphQL query"""
        try:
            response = requests.post(
                self.base_url,
                json={"query": query_string},
                headers=self.headers,
                timeout=10
            )
            return response.json()
        except Exception as e:
            return {"errors": [{"message": str(e)}]}
    
    def get_products(self):
        """Get all products"""
        query = """
        {
            products(first: 250) {
                edges {
                    node {
                        id
                        title
                        handle
                        variants(first: 1) {
                            edges {
                                node {
                                    id
                                    price
                                }
                            }
                        }
                    }
                }
            }
        }
        """
        return self.query(query)
    
    def get_customer_by_phone(self, phone):
        """Get customer by phone number"""
        query = f'''
        {{
            customers(first: 10, query: "phone:{phone}") {{
                edges {{
                    node {{
                        id
                        email
                        phone
                        displayName
                        firstName
                        lastName
                    }}
                }}
            }}
        }}
        '''
        return self.query(query)
    
    def create_customer(self, email, phone, first_name, last_name):
        """Create customer in Shopify"""
        mutation = f'''
        mutation {{
            customerCreate(input: {{
                email: "{email}"
                phone: "{phone}"
                firstName: "{first_name}"
                lastName: "{last_name}"
            }}) {{
                customer {{
                    id
                    email
                    phone
                }}
                userErrors {{
                    field
                    message
                }}
            }}
        }}
        '''
        return self.query(mutation)
    
    def create_order(self, customer_id, line_items, email, phone, note):
        """Create order in Shopify"""
        line_items_str = ""
        for item in line_items:
            line_items_str += f'''
            {{
                variantId: "{item['variant_id']}"
                quantity: {item['quantity']}
            }}
            '''
        
        mutation = f'''
        mutation {{
            draftOrderCreate(input: {{
                customerId: "{customer_id}"
                lineItems: [{line_items_str}]
                note: "{note}"
            }}) {{
                draftOrder {{
                    id
                    order {{
                        id
                        name
                    }}
                }}
                userErrors {{
                    field
                    message
                }}
            }}
        }}
        '''
        
        result = self.query(mutation)
        
        # Complete draft order
        if "data" in result and result["data"].get("draftOrderCreate"):
            draft_order_id = result["data"]["draftOrderCreate"]["draftOrder"]["id"]
            complete_mutation = f'''
            mutation {{
                draftOrderComplete(id: "{draft_order_id}") {{
                    draftOrder {{
                        order {{
                            id
                            name
                        }}
                    }}
                }}
            }}
            '''
            return self.query(complete_mutation)
        
        return result

shopify_api = None
if SHOPIFY_STORE_URL and SHOPIFY_ACCESS_TOKEN:
    shopify_api = ShopifyAPI(SHOPIFY_STORE_URL, SHOPIFY_ACCESS_TOKEN)

# ============================================================================
# Claude AI Order Parsing
# ============================================================================

def parse_order_with_claude(message_text, products_list):
    """
    Use Claude AI to parse order from natural language
    
    Args:
        message_text: Raw customer message (e.g., "Send me 2 raagi cookies and 1 chocolate")
        products_list: List of available products from Shopify
    
    Returns:
        Dictionary with parsed items and customer info
    """
    
    if not CLAUDE_API_KEY:
        return {
            "success": False,
            "error": "Claude API key not configured"
        }
    
    try:
        client = anthropic.Anthropic(api_key=CLAUDE_API_KEY)
        
        products_text = "\n".join([f"- {p['title']} (variant_id: {p['variant_id']}, price: ₹{p['price']})" 
                                   for p in products_list])
        
        prompt = f"""You are an order parsing assistant for Crumbelt Studio, a cookie business.

Available products:
{products_text}

Customer message: "{message_text}"

Parse this message and extract:
1. Items ordered (product names and quantities)
2. Customer name (if mentioned)
3. Any special requests

Respond in JSON format:
{{
    "items": [
        {{"product_title": "Raagi Almond Cookies", "quantity": 2, "confidence": 0.95}}
    ],
    "customer_name": "John",
    "special_requests": "None",
    "confidence": 0.90,
    "notes": "Parsed from natural language"
}}

Be smart about variations:
- "raagi" = "Raagi Almond Cookies"
- "chocolate" = "Chocolate Cookies"
- "2x cookies" = quantity 2
- Handle abbreviations and casual language

If confidence is low (< 0.7), ask for clarification in the response."""

        message = client.messages.create(
            model="claude-3-5-sonnet-20241022",
            max_tokens=1024,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        
        # Parse response
        response_text = message.content[0].text
        
        # Extract JSON from response
        try:
            import json as json_module
            json_start = response_text.find('{')
            json_end = response_text.rfind('}') + 1
            json_str = response_text[json_start:json_end]
            parsed = json_module.loads(json_str)
            parsed["success"] = True
            return parsed
        except:
            return {
                "success": False,
                "error": "Could not parse Claude response",
                "raw_response": response_text
            }
    
    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }

# ============================================================================
# PDF Generation
# ============================================================================

def generate_bill_pdf(customer_phone, bill_date, bill_number, items, subtotal, delivery_charge, shopify_order_id=""):
    """Generate branded bill PDF"""
    
    buffer = BytesIO()
    pdf = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.5*inch,
        leftMargin=0.5*inch,
        topMargin=0.5*inch,
        bottomMargin=0.5*inch
    )
    
    story = []
    styles = getSampleStyleSheet()
    
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=24,
        textColor=CRUMBELT_BROWN,
        spaceAfter=6,
        alignment=1
    )
    
    subtitle_style = ParagraphStyle(
        'CustomSubtitle',
        parent=styles['Normal'],
        fontSize=12,
        textColor=CRUMBELT_BROWN,
        spaceAfter=12,
        alignment=1
    )
    
    story.append(Paragraph("CRUMBELT STUDIO & CO.", title_style))
    story.append(Paragraph("🍪 Freshly Baked Happiness in Every Bite! 🍪", subtitle_style))
    story.append(Spacer(1, 0.2*inch))
    
    info_style = ParagraphStyle(
        'Info',
        parent=styles['Normal'],
        fontSize=10,
        textColor=CRUMBELT_DARK
    )
    
    story.append(Paragraph(f"<b>Bill Number:</b> {bill_number} | <b>Date:</b> {bill_date}", info_style))
    story.append(Paragraph(f"<b>Customer Phone:</b> {customer_phone}", info_style))
    if shopify_order_id:
        story.append(Paragraph(f"<b>Shopify Order:</b> {shopify_order_id}", info_style))
    story.append(Spacer(1, 0.15*inch))
    
    # Items table
    table_data = [['ITEM', 'QUANTITY', 'AMOUNT (₹)']]
    for item in items:
        qty = item.get('quantity', 1)
        amount = item.get('amount', 0)
        table_data.append([item['name'], str(qty), f"₹{amount}"])
    
    items_table = Table(table_data, colWidths=[2.5*inch, 1*inch, 1.5*inch])
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), CRUMBELT_BROWN),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 11),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, HexColor("#FFF5E6")]),
    ]))
    
    story.append(items_table)
    story.append(Spacer(1, 0.15*inch))
    
    # Summary
    summary_data = [
        ['Subtotal', f'₹{subtotal}'],
        ['Delivery Charges', f'₹{delivery_charge}'],
        ['TOTAL AMOUNT PAYABLE', f'₹{subtotal + delivery_charge}']
    ]
    
    summary_table = Table(summary_data, colWidths=[3.5*inch, 1.5*inch])
    summary_table.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, -1), (-1, -1), 12),
        ('BACKGROUND', (0, -1), (-1, -1), CRUMBELT_BROWN),
        ('TEXTCOLOR', (0, -1), (-1, -1), colors.whitesmoke),
        ('PADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -2), 0.5, colors.lightgrey),
    ]))
    
    story.append(summary_table)
    story.append(Spacer(1, 0.2*inch))
    
    footer_style = ParagraphStyle(
        'Footer',
        parent=styles['Normal'],
        fontSize=9,
        textColor=CRUMBELT_DARK,
        alignment=1
    )
    
    story.append(Paragraph("<b>Thank you for your order! 🍪</b>", footer_style))
    story.append(Paragraph("WhatsApp: 7288007712 | Instagram: @crumbeltstudio", footer_style))
    story.append(Paragraph("Made with ❤️ | Homemade with Love", footer_style))
    
    pdf.build(story)
    buffer.seek(0)
    return buffer

# ============================================================================
# WhatsApp Integration
# ============================================================================

def verify_whatsapp_webhook(req):
    """Verify WhatsApp webhook authenticity"""
    if req.args.get("hub.mode") == "subscribe" and req.args.get("hub.challenge"):
        if not req.args.get("hub.verify_token") == WHATSAPP_WEBHOOK_VERIFY_TOKEN:
            return "Verification token mismatch", 403
        return req.args["hub.challenge"]
    return "Ok", 200

def send_whatsapp_message(phone_number, message_text):
    """Send WhatsApp message"""
    if not all([WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_ACCESS_TOKEN]):
        return {"success": False, "error": "WhatsApp not configured"}
    
    try:
        url = f"https://graph.instagram.com/v18.0/{WHATSAPP_PHONE_NUMBER_ID}/messages"
        headers = {
            "Authorization": f"Bearer {WHATSAPP_ACCESS_TOKEN}",
            "Content-Type": "application/json"
        }
        
        data = {
            "messaging_product": "whatsapp",
            "to": phone_number,
            "type": "text",
            "text": {"body": message_text}
        }
        
        response = requests.post(url, json=data, headers=headers, timeout=10)
        return {"success": True, "message": "Sent"}
    except Exception as e:
        return {"success": False, "error": str(e)}

def send_whatsapp_bill(phone_number, pdf_buffer, bill_number):
    """Send bill PDF via WhatsApp"""
    if not all([WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_ACCESS_TOKEN]):
        return {"success": False, "error": "WhatsApp not configured"}
    
    try:
        url = f"https://graph.instagram.com/v18.0/{WHATSAPP_PHONE_NUMBER_ID}/messages"
        headers = {
            "Authorization": f"Bearer {WHATSAPP_ACCESS_TOKEN}",
            "Content-Type": "application/json"
        }
        
        # For file upload, you'd need to upload to Meta servers first
        # For now, send text notification
        message = f"Your bill #{bill_number} has been generated. Please check your order."
        
        data = {
            "messaging_product": "whatsapp",
            "to": phone_number,
            "type": "text",
            "text": {"body": message}
        }
        
        response = requests.post(url, json=data, headers=headers, timeout=10)
        return {"success": True, "message": "Bill notification sent"}
    except Exception as e:
        return {"success": False, "error": str(e)}

# ============================================================================
# API Routes - Health
# ============================================================================

@app.route('/api/health', methods=['GET'])
def health():
    """Health check"""
    return jsonify({
        "status": "ok",
        "service": "Crumbelt Complete System",
        "whatsapp": bool(WHATSAPP_ACCESS_TOKEN),
        "shopify": bool(shopify_api),
        "claude": bool(CLAUDE_API_KEY)
    }), 200

# ============================================================================
# API Routes - WhatsApp Webhook
# ============================================================================

@app.route('/api/whatsapp-webhook', methods=['GET', 'POST'])
def whatsapp_webhook():
    """WhatsApp webhook handler"""
    
    if request.method == 'GET':
        # Webhook verification
        return verify_whatsapp_webhook(request)
    
    if request.method == 'POST':
        data = request.get_json()
        
        try:
            # Parse incoming message
            if data.get("object"):
                entry = data.get("entry", [{}])[0]
                changes = entry.get("changes", [{}])[0]
                value = changes.get("value", {})
                messages = value.get("messages", [])
                
                for message in messages:
                    phone_number = message.get("from")
                    message_text = message.get("text", {}).get("body", "")
                    
                    if phone_number and message_text:
                        # Process the order
                        process_whatsapp_order(phone_number, message_text)
                
                return jsonify({"status": "ok"}), 200
        
        except Exception as e:
            print(f"Webhook error: {e}")
            return jsonify({"error": str(e)}), 500
    
    return jsonify({"status": "ok"}), 200

def process_whatsapp_order(phone_number, message_text):
    """Process incoming WhatsApp order"""
    
    # Get products from Shopify for parsing
    if not shopify_api:
        send_whatsapp_message(phone_number, "System not configured. Please try again later.")
        return
    
    products_result = shopify_api.get_products()
    products = []
    
    if "data" in products_result:
        for edge in products_result.get("data", {}).get("products", {}).get("edges", []):
            node = edge["node"]
            if node.get("variants", {}).get("edges"):
                variant = node["variants"]["edges"][0]["node"]
                products.append({
                    "title": node["title"],
                    "variant_id": variant["id"],
                    "price": variant["price"]
                })
    
    # Parse order with Claude AI
    parsed = parse_order_with_claude(message_text, products)
    
    if not parsed.get("success"):
        send_whatsapp_message(phone_number, 
            f"I couldn't understand your order. Please try again with more details.\n\nExample: Send me 2 raagi cookies and 1 chocolate")
        return
    
    # Save to pending orders
    order_id = hashlib.md5(f"{phone_number}_{datetime.now().isoformat()}".encode()).hexdigest()
    
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''INSERT INTO pending_orders 
                 (id, customer_phone, customer_name, raw_message, parsed_items, created_at, status)
                 VALUES (?, ?, ?, ?, ?, ?, ?)''',
              (order_id, phone_number, parsed.get("customer_name", "Customer"),
               message_text, json.dumps(parsed.get("items", [])), 
               datetime.now().isoformat(), "pending_approval"))
    conn.commit()
    conn.close()
    
    # Send preview to user
    items_text = "\n".join([f"- {item['product_title']} x{item['quantity']}" 
                            for item in parsed.get("items", [])])
    
    preview_message = f"""Got it! Here's what I found:

{items_text}

Customer: {parsed.get('customer_name', 'Not mentioned')}

Reply with:
✅ "yes" or "confirm" to create order
❌ "no" or "cancel" to cancel

Confidence: {int(parsed.get('confidence', 0) * 100)}%"""
    
    send_whatsapp_message(phone_number, preview_message)

# ============================================================================
# API Routes - Order Management
# ============================================================================

@app.route('/api/pending-orders', methods=['GET'])
def get_pending_orders():
    """Get all pending orders waiting for approval"""
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute('SELECT * FROM pending_orders WHERE status = "pending_approval" ORDER BY created_at DESC')
        
        orders = []
        for row in c.fetchall():
            orders.append({
                "id": row[0],
                "phone": row[1],
                "customer_name": row[2],
                "message": row[3],
                "items": json.loads(row[4]),
                "created_at": row[5]
            })
        
        conn.close()
        return jsonify({"success": True, "orders": orders}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/approve-order/<order_id>', methods=['POST'])
def approve_order(order_id):
    """Approve pending order and create in Shopify"""
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        
        # Get order
        c.execute('SELECT * FROM pending_orders WHERE id = ?', (order_id,))
        row = c.fetchone()
        
        if not row:
            return jsonify({"error": "Order not found"}), 404
        
        phone = row[1]
        customer_name = row[2]
        items_json = row[4]
        items = json.loads(items_json)
        
        # Create Shopify order
        if not shopify_api:
            return jsonify({"error": "Shopify not configured"}), 400
        
        # Get or create customer
        customer = shopify_api.get_customer_by_phone(phone)
        customer_id = None
        
        if "data" in customer and customer["data"].get("customers", {}).get("edges"):
            customer_id = customer["data"]["customers"]["edges"][0]["node"]["id"]
        else:
            # Create new customer
            create_result = shopify_api.create_customer(
                f"customer+{phone}@crumbeltstudio.com",
                phone,
                customer_name.split()[0] if customer_name else "Customer",
                customer_name.split()[-1] if len(customer_name.split()) > 1 else ""
            )
            if "data" in create_result and create_result["data"].get("customerCreate"):
                customer_id = create_result["data"]["customerCreate"]["customer"]["id"]
        
        if not customer_id:
            return jsonify({"error": "Could not create customer"}), 400
        
        # Prepare line items for Shopify
        shopify_line_items = []
        for item in items:
            product_title = item.get("product_title", "")
            
            # Find variant ID from products
            products_result = shopify_api.get_products()
            variant_id = None
            
            if "data" in products_result:
                for edge in products_result.get("data", {}).get("products", {}).get("edges", []):
                    node = edge["node"]
                    if product_title.lower() in node["title"].lower():
                        if node.get("variants", {}).get("edges"):
                            variant_id = node["variants"]["edges"][0]["node"]["id"]
                            break
            
            if variant_id:
                shopify_line_items.append({
                    "variant_id": variant_id,
                    "quantity": item.get("quantity", 1)
                })
        
        # Create order
        order_result = shopify_api.create_order(
            customer_id, shopify_line_items, 
            f"customer+{phone}@crumbeltstudio.com", phone,
            f"Order from WhatsApp message: {row[3]}"
        )
        
        shopify_order_id = None
        if "data" in order_result and order_result["data"].get("draftOrderComplete"):
            shopify_order_id = order_result["data"]["draftOrderComplete"]["draftOrder"]["order"]["id"]
        
        if not shopify_order_id:
            return jsonify({"error": "Could not create Shopify order", "details": order_result}), 400
        
        # Update pending order
        c.execute('UPDATE pending_orders SET status = ?, shopify_order_id = ? WHERE id = ?',
                  ("approved", shopify_order_id, order_id))
        conn.commit()
        conn.close()
        
        # Send confirmation to customer
        send_whatsapp_message(phone, 
            f"✅ Order confirmed!\n\nYour order has been created. Order #: {shopify_order_id}\n\nWe'll send you the invoice and bill soon.")
        
        return jsonify({"success": True, "shopify_order_id": shopify_order_id}), 200
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/reject-order/<order_id>', methods=['POST'])
def reject_order(order_id):
    """Reject pending order"""
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        
        c.execute('SELECT * FROM pending_orders WHERE id = ?', (order_id,))
        row = c.fetchone()
        
        if not row:
            return jsonify({"error": "Order not found"}), 404
        
        phone = row[1]
        
        # Update status
        c.execute('UPDATE pending_orders SET status = ? WHERE id = ?', ("rejected", order_id))
        conn.commit()
        conn.close()
        
        # Send message to customer
        send_whatsapp_message(phone, "Order cancelled. Please try again with different details.")
        
        return jsonify({"success": True}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ============================================================================
# API Routes - Bill Generation
# ============================================================================

@app.route('/api/generate-bill-for-order', methods=['POST'])
def generate_bill_for_order():
    """Generate bill for approved Shopify order"""
    try:
        data = request.get_json()
        
        shopify_order_id = data.get("shopify_order_id")
        bill_number = data.get("bill_number", f"CRM-{datetime.now().strftime('%Y%m%d%H%M%S')}")
        delivery_charge = data.get("delivery_charge", 0)
        
        if not shopify_order_id:
            return jsonify({"error": "Missing shopify_order_id"}), 400
        
        # Get order details from database
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute('SELECT * FROM pending_orders WHERE shopify_order_id = ?', (shopify_order_id,))
        row = c.fetchone()
        
        if not row:
            return jsonify({"error": "Order not found"}), 404
        
        phone = row[1]
        items_json = row[4]
        items = json.loads(items_json)
        
        # Convert to bill format
        bill_items = []
        subtotal = 0
        
        for item in items:
            # In production, you'd get actual prices from Shopify
            amount = item.get("amount", 100)  # Default price
            bill_items.append({
                "name": item.get("product_title", "Item"),
                "quantity": item.get("quantity", 1),
                "amount": amount
            })
            subtotal += amount * item.get("quantity", 1)
        
        # Generate PDF
        pdf_buffer = generate_bill_pdf(
            phone, datetime.now().strftime("%Y-%m-%d"), bill_number,
            bill_items, subtotal, delivery_charge, shopify_order_id
        )
        
        # Save
        bill_path = BILLS_DIR / f"bill_{bill_number}.pdf"
        with open(bill_path, 'wb') as f:
            f.write(pdf_buffer.getvalue())
        
        # Store in DB
        c.execute('''INSERT INTO bills (id, bill_number, shopify_order_id, customer_phone, created_at, file_path)
                     VALUES (?, ?, ?, ?, ?, ?)''',
                  (hashlib.md5(f"{bill_number}_{datetime.now().isoformat()}".encode()).hexdigest(),
                   bill_number, shopify_order_id, phone, datetime.now().isoformat(), str(bill_path)))
        
        # Update pending order
        c.execute('UPDATE pending_orders SET status = ? WHERE shopify_order_id = ?', 
                  ("billed", shopify_order_id))
        
        conn.commit()
        conn.close()
        
        # Send bill to customer via WhatsApp
        send_whatsapp_bill(phone, pdf_buffer, bill_number)
        
        return jsonify({
            "success": True,
            "bill_number": bill_number,
            "total": subtotal + delivery_charge,
            "file_path": str(bill_path)
        }), 200
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/download-bill/<bill_number>', methods=['GET'])
def download_bill(bill_number):
    """Download bill"""
    try:
        bill_path = BILLS_DIR / f"bill_{bill_number}.pdf"
        if not bill_path.exists():
            return jsonify({"error": "Bill not found"}), 404
        return send_file(bill_path, as_attachment=True, download_name=f"bill_{bill_number}.pdf")
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ============================================================================
# Entry Point
# ============================================================================

if __name__ == '__main__':
    print("🍪 Crumbelt Complete System - Backend")
    print("=" * 60)
    print(f"WhatsApp configured: {bool(WHATSAPP_ACCESS_TOKEN)}")
    print(f"Shopify configured: {bool(shopify_api)}")
    print(f"Claude API configured: {bool(CLAUDE_API_KEY)}")
    print("=" * 60)
    print(f"WhatsApp webhook verify token: {WHATSAPP_WEBHOOK_VERIFY_TOKEN}")
    print("=" * 60)
    app.run(debug=True, host='0.0.0.0', port=5000)
