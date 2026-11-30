OrderAudit – Order-to-Audit Management System

An integrated order, inventory, production, costing and accounting management system for small-scale food manufacturers.

Developed by Sushovan Bandopadhyay for the Centre for Digital Infrastructure (CDI), NIT Tiruchirappalli Internship Shortlisting Task.

---

🌐 Live Demo & Repository

Resource| Link
Live Application| https://order-to-audit-system-bhej.onrender.com/login

GitHub Repository| https://github.com/susho07/order-to-audit-system

---

1. Project Overview

OrderAudit is a web-based management system designed for small-scale food manufacturing businesses producing packaged snacks such as Murukku, Mixture, Chips and Sweets.

In traditional small manufacturing businesses, sales orders, production records, inventory, billing and accounting are often maintained separately using notebooks, spreadsheets and different applications.

This creates problems such as:

- Repeated data entry and human errors.
- Difficulty tracking raw-material consumption.
- Differences between planned and actual production.
- Unidentified material wastage.
- Inaccurate finished-goods inventory.
- Difficulty calculating the actual cost per packet.
- Time-consuming GST and monthly audit preparation.

OrderAudit solves this problem by connecting the complete business workflow in one application.

The system connects two major workflows:

Sales Workflow

Salesman Order → Admin Verification → GST Invoice → Dispatch → Finished Goods Stock Deduction → Payment Collection.

Production Workflow

Raw Material Purchase → Inventory → BOM-based Production → Actual Consumption → Finished Goods Addition → Variance Analysis → Costing.

Both workflows contribute to inventory accuracy and audit-ready reports.

---

2. Technology Stack

Technology| Purpose
Python| Main programming language
Flask| Backend web framework
SQLite| Relational database
HTML/CSS| User interface
JavaScript| Client-side functionality
ReportLab| PDF invoice and report generation
openpyxl| Excel export
pytest| Automated testing
Docker| Containerized deployment
Render| Cloud hosting

Why this technology stack?

Flask was selected because it is lightweight and suitable for building a modular web application. SQLite provides relational database storage without requiring a separate database server, making the prototype straightforward to deploy and demonstrate.

The interface uses mobile-friendly, server-rendered HTML to support field salesmen and users working with limited network connectivity.

---

3. User Roles and Access Control

The application supports six roles.

Role| Main Responsibilities
Salesman| Place customer orders, view order status and customer-wise sales
Admin| Verify orders, manage billing, dispatch and payments
Production| Record purchases, production runs, overheads and stock adjustments
Owner| Monitor business performance, inventory and alerts
Auditor| Access reports and audit information in read-only mode

Each role has a dedicated login and role-based access permissions.

---

4. Features Implemented

4.1 Sales and Order Management

- Mobile-friendly salesman order entry.
- Customer and product selection.
- Automatic price retrieval.
- Order submission directly to the factory.
- Admin order verification and approval.
- Order quantity and price editing.
- Finished-stock availability checks.
- Offline order capture with automatic synchronization.
- Order status tracking.
- Customer-wise sales information.

4.2 GST Billing and Invoicing

- Automatic GST invoice generation.
- Seller GSTIN and HSN information.
- CGST and SGST for intra-state transactions.
- IGST for inter-state transactions.
- Financial-year-based invoice numbering.
- Invoice PDF generation.
- Invoice sharing through available share links.
- Partial dispatch.
- Customer returns and GST-reversing credit notes.
- Invoice cancellation through credit notes rather than deletion.

4.3 Production and Bill of Materials (BOM)

- Raw-material and packaging masters.
- Finished-product masters.
- Product-specific BOM configuration.
- Expected yield per batch.
- Multiple production runs.
- Actual raw-material consumption.
- Good output and damaged quantity recording.
- Automatic raw-material stock deduction.
- Automatic finished-goods stock addition.
- Planned versus actual consumption comparison.
- Production yield variance.
- Automatic variance alerts beyond 3% tolerance.
- Production run correction through reversal entries.

4.4 Inventory Management

Separate inventory tracking for:

- Raw materials.
- Packaging materials.
- Finished goods.

Additional functionality:

- Ledger-based stock movements.
- Purchase receipts.
- Production issues and receipts.
- Dispatch and returns.
- Stock adjustments.
- Reorder levels and low-stock alerts.
- Batch and expiry tracking.
- First-Expiry-First-Out (FEFO) dispatch.
- Expired finished-goods exclusion from saleable stock.

4.5 Costing

- Weighted-average raw-material valuation.
- Production material costing.
- Packaging costing.
- Labour overhead allocation.
- Gas and power overhead allocation.
- Cost per good packet.
- Selling-price comparison.
- Estimated margin per packet.

4.6 Reports and Audit

The reporting module includes:

1. Sales Register
2. Credit Notes
3. Customer-wise Sales
4. Product-wise Sales
5. GSTR-1 Summary
6. HSN Report
7. GSTR-3B Summary
8. Purchase Register
9. Stock Report
10. Stock Summary
11. Batch Stock
12. Ledger
13. Production Report
14. Collections Report
15. Outstanding Report
16. Ageing Report
17. Visits Report
18. Audit Report

Reports support date-range filtering and available export formats, including CSV, Excel and PDF.

4.7 Additional Features

- Owner dashboard.
- Tamil language interface.
- Salesman visit log with GPS check-in.
- Production planning from pending orders.
- Tally-compatible XML export.
- E-invoice JSON generation.
- E-way bill JSON generation.
- Audit trail for important transactions.

Integration note: Tally XML and e-invoice/e-way bill features are prototype exports and mock payload generation. They do not provide live Tally synchronization or live government portal connectivity.

---

5. Mandatory Benchmark Scenario

The application is designed to demonstrate the benchmark scenario provided in the internship problem statement.

Master Data – Murukku 200 g

One production batch is expected to produce 200 packets.

Raw Material| Quantity per Batch| Unit
Flour| 40| kg
Cooking Oil| 10| litre
Salt and Spice Mix| 1.2| kg
200 g Pouch| 200| pieces
Carton| 10| pieces

Opening Stock

Item| Opening Stock
Flour| 100 kg
Cooking Oil| 30 L
Salt and Spice Mix| 5 kg
200 g Pouch| 500 pieces
Carton| 30 pieces
Murukku 200 g| 50 packets

Benchmark Execution

1. Purchase 60 kg of flour at ₹45/kg.
2. Start one Murukku 200 g production batch.
3. Issue 40 kg flour, 10.5 L oil and 1.2 kg spice mix.
4. Record 188 good packets and 6 damaged pouches.
5. Record 9 cartons used.
6. Salesman A places an order for 150 packets for Retailer A.
7. Admin approves, invoices and dispatches the order.
8. Salesman B places an order for 120 packets for Distributor B.
9. System identifies insufficient stock.
10. Record ₹4,000 payment from Retailer A.
11. Add ₹1,200 labour and ₹600 gas/power overheads.
12. Generate the relevant business and audit reports.

Expected Benchmark Results

Check| Result
Flour closing balance| 120 kg
Cooking oil closing balance| 19.5 L
Pouch closing balance| 306 pieces
Carton closing balance| 21 pieces
Finished goods after production| 238 packets
Finished goods after dispatch| 88 packets
Yield variance| -6%, flagged
Oil consumption variance| +5%, flagged
Retailer A taxable value| ₹7,500
CGST| ₹187.50
SGST| ₹187.50
Total invoice| ₹7,875
Retailer A outstanding| ₹3,875
Distributor B shortage| 32 packets
Cost per packet| ₹31.14
Approximate margin per packet| ₹18.86

---

6. Production Cost Calculation

The system uses the Weighted Average Cost Method for raw-material valuation.

Flour valuation

Opening flour:

100 kg × ₹42 = ₹4,200

New purchase:

60 kg × ₹45 = ₹2,700

Weighted-average flour rate:

(₹4,200 + ₹2,700) / 160 kg

= ₹43.125 per kg

Production cost

Component| Cost
Flour – 40 kg| ₹1,725
Cooking oil – 10.5 L| ₹1,470
Salt and spice mix – 1.2 kg| ₹240
Pouches – 194 pieces| ₹485
Cartons – 9 pieces| ₹135
Labour| ₹1,200
Gas and power| ₹600
Total production cost| ₹5,855

Cost per packet

₹5,855 / 188 good packets

= ₹31.14 per packet

Approximate margin

Selling price = ₹50

Cost per packet = ₹31.14

Margin = ₹18.86 per packet

Overheads are allocated entirely to the good output of the production run.

---

7. Inventory and Database Design

The system uses a relational SQLite database.

The stock ledger is the single source of truth for inventory movements.

Stock balances are calculated from ledger entries rather than relying on manually overwritten stock numbers.

Stock calculation:

Closing Stock = Opening Stock + Receipts − Issues ± Adjustments

Every stock movement references its source document, such as:

- Purchase.
- Opening stock.
- Production run.
- Production reversal.
- Invoice dispatch.
- Credit note.
- Stock adjustment.

Accuracy

- Quantities are represented using integer milli-units.
- Money is represented using integer paise.
- Rounding uses explicit half-up integer calculations.
- Units such as grams and millilitres are converted into the item's configured unit.
- Carton quantities can be converted into packet quantities using the product configuration.

For the complete database model and calculation logic, see "DESIGN.md" (DESIGN.md).

---

8. Variance Calculation

The application compares planned consumption with actual consumption.

Consumption variance:

(Actual Consumption − Planned Consumption) / Planned Consumption × 100

Yield variance:

(Actual Good Output − Expected Output) / Expected Output × 100

A variance is flagged when its absolute value exceeds 3%.

In the benchmark:

- Expected output = 200 packets.
- Actual good output = 188 packets.
- Yield variance = -6%.

For cooking oil:

- Planned consumption = 10 L.
- Actual consumption = 10.5 L.
- Consumption variance = +5%.

Both are flagged by the system.

---

9. Installation and Local Setup

Requirements

- Python 3.10 or later.
- pip.
- Git.

Step 1: Clone the repository

git clone https://github.com/susho07/order-to-audit-system.git
cd order-to-audit-system

Step 2: Install dependencies

pip install -r requirements.txt

Step 3: Initialize the database

python seed.py

Step 4: Start the application

python app.py

Open:

http://localhost:5000

Docker Setup

Alternatively:

docker compose up --build

Open:

http://localhost:5000

The Docker configuration keeps application data in a persistent volume.

---

10. Hosted Deployment

The application is deployed using Render.

Live URL:

https://order-to-audit-system-bhej.onrender.com/login

The repository includes:

- "render.yaml"
- "Procfile"
- "Dockerfile"

These files support deployment configuration.

For a new deployment:

1. Open Render.
2. Select New Blueprint.
3. Connect the GitHub repository.
4. Apply the configuration from "render.yaml".
5. Wait for deployment to finish.
6. Open the generated application URL.

The Render configuration includes persistent storage and a generated application secret.

---

11. Demo Login Credentials

All accounts use the demo password:

Password: "demo123"

Role| Username
Admin| "admin"
Salesman A| "sales_a"
Salesman B| "sales_b"
Production| "prod"
Owner| "owner"
Auditor| "auditor"

These accounts are intended only for demonstration with dummy data.

Do not use real customer, supplier or business information in the public demo.

---

12. Automated Testing

The project includes automated tests using pytest.

Run:

pytest

The test suite covers:

- Benchmark production calculations.
- GST calculations and IGST.
- Stock ledger identity.
- Unit conversions.
- Production reversal.
- Shared BOM functionality.
- Batch and expiry handling.
- FEFO stock dispatch.
- Partial dispatch.
- Customer returns.
- Credit notes.
- E-invoice payload generation.
- Tally XML exports.
- Visit tracking.
- Input validation.

The benchmark calculations and important business operations are covered by automated tests.

---

13. Known Limitations and Future Improvements

The current version is a working prototype, not a complete enterprise ERP.

Known limitations:

1. Pending orders do not reserve finished-goods stock against other pending orders.
2. An invoice currently supports one line per product without duplicate product lines.
3. E-invoice and e-way bill functionality generates mock payloads rather than communicating with government portals.
4. Tally export is file-based and does not provide live synchronization.
5. Tamil translations are an initial implementation and should be reviewed by a native speaker.
6. Offline order synchronization depends on network availability for submission.
7. Production and inventory workflows can be expanded with stronger concurrent transaction handling and additional integration testing.

Future Improvements

- Live accounting software integration.
- Government e-invoice API integration.
- Advanced stock reservation.
- Better production scheduling.
- Multi-warehouse support.
- More detailed analytics.
- Improved mobile user experience.
- Automated backup and recovery.
- Advanced user permission management.

---

14. Project Structure

orderaudit/
│
├── app.py
├── core.py
├── seed.py
│
├── test_benchmark.py
├── test_features.py
│
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── render.yaml
├── Procfile
│
├── README.md
├── DESIGN.md
└── DEMO_SCRIPT.md

Main Files

File| Purpose
"app.py"| Flask routes, authentication and application interface
"core.py"| Business logic, inventory, BOM, production, costing and calculations
"seed.py"| Database initialization and benchmark seed data
"test_benchmark.py"| Benchmark scenario tests
"test_features.py"| Additional feature tests
"DESIGN.md"| Database and system design documentation
"DEMO_SCRIPT.md"| Demonstration walkthrough

---

15. Conclusion

OrderAudit demonstrates how a small-scale food manufacturing business can manage its complete operational workflow through one integrated application.

By connecting salesman orders, GST billing, production, BOM-based consumption, inventory, costing, payments and audit reports, the system reduces manual data entry and improves transaction traceability.

The primary focus of the project is accurate production and inventory management, particularly the comparison of planned versus actual material consumption and production yield.

The mandatory Murukku 200 g benchmark demonstrates how raw-material purchases, production consumption, finished-goods stock, customer orders, invoicing, payments and costing are connected.

Project developed by Sushovan Bandopadhyay

GitHub: https://github.com/susho07/order-to-audit-system

Live Demo: https://order-to-audit-system-bhej.onrender.com/login

Thank you.
