# A live run, from enquiry to payment

One order through five dashboards. These steps were rehearsed with the ready logins, in this order, and ended with the order completed, the invoice paid and the books balanced.

**Before the visitors come**

1. **Inventory and Warehouse:** add a warehouse.
2. **Purchase:** open Suppliers, add a supplier, approve it, and add its rate for the product you will sell. Without the rate, step 4 below asks for one.
3. **Sales Manager:** open the Pipeline board and check that it is empty, or note what is on it.
4. Choose a product with no free stock. The shortage is what makes the run interesting.

**The run**

1. **Employee and Field Sales:** open Customers and add the customer. On My day, choose New quotation, enter 5 pieces at 10% discount and submit it.
2. **Sales Manager:** open the approval from the bell and approve the quotation.
3. **Employee and Field Sales:** send the quotation, mark it accepted, turn it into an order and confirm it. The missing 5 pieces become a purchase requisition by themselves.
4. **Purchase:** open Requisition review, approve the requisition, order from the supplier and submit the order.
5. **Inventory and Warehouse:** open Receive goods, receive the 5 pieces and record the inspection.
6. **Owner Command Centre:** approve the receipt. The person who received goods cannot approve them.
7. **Inventory and Warehouse:** post the receipt to stock. Pick and pack the order.
8. **Accounts:** make the invoice from the packed goods. Type the e-way bill number when it is asked for.
9. **Inventory and Warehouse:** open Dispatch, send the goods and mark them delivered. Without the invoice, dispatch is refused.
10. **Accounts:** record the customer's payment for the full amount.
11. **Owner Command Centre:** the sale, the purchase and the money received are all on the page.

**Leave out:** the AI screens, which have nothing behind them. WhatsApp messages are prepared and sent by hand.

**Practise first** on the saved TEST records: `python scripts/test.py open`, then http://localhost:8211.
