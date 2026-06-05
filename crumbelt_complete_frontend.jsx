import React, { useState, useEffect } from 'react';
import { Check, X, Download, RefreshCw, Clock, CheckCircle } from 'lucide-react';

const CrumbeltCompleteSystem = () => {
  const [activeTab, setActiveTab] = useState('pending');
  const [pendingOrders, setPendingOrders] = useState([]);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');

  // Fetch pending orders on mount
  useEffect(() => {
    fetchPendingOrders();
    // Poll every 10 seconds for new orders
    const interval = setInterval(fetchPendingOrders, 10000);
    return () => clearInterval(interval);
  }, []);

  const fetchPendingOrders = async () => {
    try {
      const response = await fetch('http://localhost:5000/api/pending-orders');
      if (response.ok) {
        const data = await response.json();
        setPendingOrders(data.orders || []);
      }
    } catch (error) {
      console.error('Failed to fetch pending orders:', error);
    }
  };

  const approveOrder = async (orderId) => {
    setLoading(true);
    try {
      const response = await fetch(`http://localhost:5000/api/approve-order/${orderId}`, {
        method: 'POST'
      });
      const data = await response.json();

      if (response.ok) {
        setMessage(`✅ Order approved! Shopify ID: ${data.shopify_order_id}`);
        fetchPendingOrders();
        setTimeout(() => setMessage(''), 3000);
      } else {
        setMessage(`❌ Error: ${data.error}`);
      }
    } catch (error) {
      setMessage(`❌ Error: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };

  const rejectOrder = async (orderId) => {
    setLoading(true);
    try {
      const response = await fetch(`http://localhost:5000/api/reject-order/${orderId}`, {
        method: 'POST'
      });

      if (response.ok) {
        setMessage('✅ Order rejected');
        fetchPendingOrders();
        setTimeout(() => setMessage(''), 3000);
      } else {
        setMessage('❌ Error rejecting order');
      }
    } catch (error) {
      setMessage(`❌ Error: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };

  const generateBill = async (orderId, shopifyOrderId) => {
    setLoading(true);
    try {
      const response = await fetch('http://localhost:5000/api/generate-bill-for-order', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          shopify_order_id: shopifyOrderId,
          delivery_charge: 0
        })
      });

      const data = await response.json();

      if (response.ok) {
        setMessage(`✅ Bill ${data.bill_number} generated and sent to WhatsApp!`);
        fetchPendingOrders();
        setTimeout(() => setMessage(''), 3000);
      } else {
        setMessage(`❌ Error: ${data.error}`);
      }
    } catch (error) {
      setMessage(`❌ Error: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-amber-50 to-orange-50">
      {/* Header */}
      <header className="bg-gradient-to-r from-amber-900 to-orange-800 text-white shadow-lg sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 py-6">
          <div className="flex items-center justify-between flex-wrap gap-4">
            <div>
              <h1 className="text-3xl font-bold">🍪 Crumbelt Order Dashboard</h1>
              <p className="text-amber-100 text-sm">WhatsApp → Shopify → Bills</p>
            </div>
            <button
              onClick={fetchPendingOrders}
              className="px-4 py-2 bg-white text-amber-900 rounded-lg hover:bg-amber-50 transition flex items-center gap-2 font-semibold"
            >
              <RefreshCw size={18} /> Refresh
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-4 py-8">
        {/* Message Display */}
        {message && (
          <div className="mb-6 p-4 bg-white border-l-4 border-amber-600 rounded shadow-md">
            <p className="text-amber-900 font-medium">{message}</p>
          </div>
        )}

        {/* Tabs */}
        <div className="flex gap-4 mb-8 flex-wrap">
          <button
            onClick={() => setActiveTab('pending')}
            className={`px-6 py-3 rounded-lg font-semibold transition-all flex items-center gap-2 ${
              activeTab === 'pending'
                ? 'bg-amber-900 text-white shadow-lg'
                : 'bg-white text-amber-900 border-2 border-amber-900 hover:bg-amber-50'
            }`}
          >
            <Clock size={20} /> Pending Approval ({pendingOrders.filter(o => o.status === 'pending_approval').length})
          </button>
          <button
            onClick={() => setActiveTab('approved')}
            className={`px-6 py-3 rounded-lg font-semibold transition-all flex items-center gap-2 ${
              activeTab === 'approved'
                ? 'bg-amber-900 text-white shadow-lg'
                : 'bg-white text-amber-900 border-2 border-amber-900 hover:bg-amber-50'
            }`}
          >
            <CheckCircle size={20} /> Ready for Bill ({pendingOrders.filter(o => o.status === 'approved').length})
          </button>
        </div>

        {/* Pending Orders - Approval Required */}
        {activeTab === 'pending' && (
          <div className="space-y-4">
            {pendingOrders.filter(o => o.status === 'pending_approval').length === 0 ? (
              <div className="bg-white rounded-xl shadow-lg p-8 text-center">
                <p className="text-amber-700 text-lg">No pending orders. All clear! ✨</p>
              </div>
            ) : (
              pendingOrders.filter(o => o.status === 'pending_approval').map(order => (
                <div key={order.id} className="bg-white rounded-xl shadow-lg p-6 border-2 border-amber-200">
                  <div className="grid md:grid-cols-3 gap-4">
                    {/* Customer Info */}
                    <div>
                      <h3 className="text-lg font-bold text-amber-900 mb-2">👤 Customer</h3>
                      <p className="text-sm text-amber-700"><strong>Name:</strong> {order.customer_name}</p>
                      <p className="text-sm text-amber-700"><strong>Phone:</strong> {order.phone}</p>
                      <p className="text-xs text-gray-500 mt-2">
                        {new Date(order.created_at).toLocaleTimeString()}
                      </p>
                    </div>

                    {/* Order Details */}
                    <div>
                      <h3 className="text-lg font-bold text-amber-900 mb-2">📦 Items</h3>
                      <ul className="space-y-1">
                        {order.items.map((item, idx) => (
                          <li key={idx} className="text-sm text-amber-700">
                            • {item.product_title} x{item.quantity}
                          </li>
                        ))}
                      </ul>
                    </div>

                    {/* Original Message */}
                    <div>
                      <h3 className="text-lg font-bold text-amber-900 mb-2">💬 Message</h3>
                      <p className="text-sm text-amber-700 italic">"{order.message}"</p>
                    </div>
                  </div>

                  {/* Action Buttons */}
                  <div className="flex gap-4 mt-6 flex-wrap">
                    <button
                      onClick={() => approveOrder(order.id)}
                      disabled={loading}
                      className="flex-1 px-6 py-3 bg-green-600 text-white rounded-lg hover:bg-green-700 transition font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
                    >
                      <Check size={20} /> Approve & Create Order
                    </button>
                    <button
                      onClick={() => rejectOrder(order.id)}
                      disabled={loading}
                      className="flex-1 px-6 py-3 bg-red-600 text-white rounded-lg hover:bg-red-700 transition font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
                    >
                      <X size={20} /> Reject
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {/* Approved Orders - Ready for Bill */}
        {activeTab === 'approved' && (
          <div className="space-y-4">
            {pendingOrders.filter(o => o.status === 'approved').length === 0 ? (
              <div className="bg-white rounded-xl shadow-lg p-8 text-center">
                <p className="text-amber-700 text-lg">No approved orders waiting for bills.</p>
              </div>
            ) : (
              pendingOrders.filter(o => o.status === 'approved').map(order => (
                <div key={order.id} className="bg-white rounded-xl shadow-lg p-6 border-2 border-blue-200">
                  <div className="grid md:grid-cols-3 gap-4">
                    {/* Customer Info */}
                    <div>
                      <h3 className="text-lg font-bold text-blue-900 mb-2">👤 Customer</h3>
                      <p className="text-sm text-blue-700"><strong>Name:</strong> {order.customer_name}</p>
                      <p className="text-sm text-blue-700"><strong>Phone:</strong> {order.phone}</p>
                      <p className="text-xs text-gray-500 mt-2">
                        Shopify Order ID: {order.shopify_order_id || 'Loading...'}
                      </p>
                    </div>

                    {/* Order Details */}
                    <div>
                      <h3 className="text-lg font-bold text-blue-900 mb-2">📦 Items</h3>
                      <ul className="space-y-1">
                        {order.items.map((item, idx) => (
                          <li key={idx} className="text-sm text-blue-700">
                            • {item.product_title} x{item.quantity}
                          </li>
                        ))}
                      </ul>
                    </div>

                    {/* Status */}
                    <div>
                      <h3 className="text-lg font-bold text-blue-900 mb-2">✅ Status</h3>
                      <p className="text-sm text-green-600 font-semibold">✓ Order Created in Shopify</p>
                      <p className="text-xs text-gray-500 mt-2">Ready to generate invoice & bill</p>
                    </div>
                  </div>

                  {/* Action Button */}
                  <div className="mt-6">
                    <button
                      onClick={() => generateBill(order.id, order.shopify_order_id)}
                      disabled={loading}
                      className="w-full px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
                    >
                      <Download size={20} /> Generate Bill & Send to WhatsApp
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="bg-amber-900 text-white mt-12">
        <div className="max-w-7xl mx-auto px-4 py-6 text-center">
          <p className="text-sm">Crumbelt Studio & Co. - Complete Order Management System</p>
          <p className="text-xs text-amber-100 mt-2">WhatsApp → Shopify → Bills in one place</p>
        </div>
      </footer>
    </div>
  );
};

export default CrumbeltCompleteSystem;
