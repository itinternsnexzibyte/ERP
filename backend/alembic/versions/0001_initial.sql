CREATE TABLE companies (
	code VARCHAR(12) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	gstin VARCHAR(20), 
	state_code VARCHAR(4) NOT NULL, 
	address VARCHAR(400), 
	phone VARCHAR(30), 
	email VARCHAR(120), 
	settings JSONB NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_companies PRIMARY KEY (id), 
	CONSTRAINT uq_companies_code UNIQUE (code)
);

CREATE TABLE users (
	email VARCHAR(160) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	phone VARCHAR(30), 
	password_hash VARCHAR(200) NOT NULL, 
	active BOOLEAN NOT NULL, 
	must_change_password BOOLEAN NOT NULL, 
	failed_logins INTEGER NOT NULL, 
	locked_until TIMESTAMP WITH TIME ZONE, 
	last_login_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_users PRIMARY KEY (id), 
	CONSTRAINT uq_users_email UNIQUE (email)
);

CREATE TABLE permissions (
	key VARCHAR(60) NOT NULL, 
	label VARCHAR(160) NOT NULL, 
	area VARCHAR(40) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_permissions PRIMARY KEY (id), 
	CONSTRAINT uq_permissions_key UNIQUE (key)
);

CREATE TABLE roles (
	key VARCHAR(40) NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	scope VARCHAR(10) NOT NULL, 
	home VARCHAR(60) NOT NULL, 
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_roles PRIMARY KEY (id), 
	CONSTRAINT uq_roles_key UNIQUE (key)
);

CREATE TABLE audit_logs (
	company_id INTEGER, 
	user_id INTEGER, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	action VARCHAR(20) NOT NULL, 
	entity VARCHAR(60) NOT NULL, 
	entity_id INTEGER, 
	changes JSONB NOT NULL, 
	ip VARCHAR(60), 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_audit_logs PRIMARY KEY (id)
);

CREATE INDEX ix_audit_logs_at ON audit_logs (at);

CREATE INDEX ix_audit_logs_user_id ON audit_logs (user_id);

CREATE INDEX ix_audit_entity ON audit_logs (entity, entity_id);

CREATE INDEX ix_audit_logs_company_id ON audit_logs (company_id);

CREATE TABLE product_categories (
	name VARCHAR(100) NOT NULL, 
	parent_id INTEGER, 
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_product_categories PRIMARY KEY (id), 
	CONSTRAINT uq_product_categories_name_parent_id UNIQUE NULLS NOT DISTINCT (name, parent_id), 
	CONSTRAINT fk_product_categories_parent_id FOREIGN KEY(parent_id) REFERENCES product_categories (id)
);

CREATE INDEX ix_product_categories_parent_id ON product_categories (parent_id);

CREATE TABLE product_units (
	code VARCHAR(12) NOT NULL, 
	name VARCHAR(60) NOT NULL, 
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_product_units PRIMARY KEY (id), 
	CONSTRAINT uq_product_units_code UNIQUE (code)
);

CREATE TABLE branches (
	code VARCHAR(12) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	address VARCHAR(400), 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_branches PRIMARY KEY (id), 
	CONSTRAINT uq_branches_company_id_code UNIQUE (company_id, code), 
	CONSTRAINT fk_branches_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_branches_company_id ON branches (company_id);

CREATE TABLE departments (
	name VARCHAR(100) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_departments PRIMARY KEY (id), 
	CONSTRAINT uq_departments_company_id_name UNIQUE (company_id, name), 
	CONSTRAINT fk_departments_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_departments_company_id ON departments (company_id);

CREATE TABLE sessions (
	token_hash VARCHAR(64) NOT NULL, 
	user_id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	ip VARCHAR(60), 
	agent VARCHAR(300), 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_sessions PRIMARY KEY (id), 
	CONSTRAINT uq_sessions_token_hash UNIQUE (token_hash), 
	CONSTRAINT fk_sessions_user_id FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT fk_sessions_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_sessions_company_id ON sessions (company_id);

CREATE INDEX ix_sessions_user_id ON sessions (user_id);

CREATE TABLE password_resets (
	token_hash VARCHAR(64) NOT NULL, 
	user_id INTEGER NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	used_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_password_resets PRIMARY KEY (id), 
	CONSTRAINT uq_password_resets_token_hash UNIQUE (token_hash), 
	CONSTRAINT fk_password_resets_user_id FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_password_resets_user_id ON password_resets (user_id);

CREATE TABLE role_permissions (
	role_id INTEGER NOT NULL, 
	permission_id INTEGER NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_role_permissions PRIMARY KEY (id), 
	CONSTRAINT uq_role_permissions_role_id_permission_id UNIQUE (role_id, permission_id), 
	CONSTRAINT fk_role_permissions_role_id FOREIGN KEY(role_id) REFERENCES roles (id), 
	CONSTRAINT fk_role_permissions_permission_id FOREIGN KEY(permission_id) REFERENCES permissions (id)
);

CREATE INDEX ix_role_permissions_role_id ON role_permissions (role_id);

CREATE INDEX ix_role_permissions_permission_id ON role_permissions (permission_id);

CREATE TABLE teams (
	name VARCHAR(100) NOT NULL, 
	leader_id INTEGER, 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_teams PRIMARY KEY (id), 
	CONSTRAINT uq_teams_company_id_name UNIQUE (company_id, name), 
	CONSTRAINT fk_teams_leader_id FOREIGN KEY(leader_id) REFERENCES users (id), 
	CONSTRAINT fk_teams_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_teams_leader_id ON teams (leader_id);

CREATE INDEX ix_teams_company_id ON teams (company_id);

CREATE TABLE doc_sequences (
	company_id INTEGER NOT NULL, 
	prefix VARCHAR(12) NOT NULL, 
	year VARCHAR(9) NOT NULL, 
	next_no INTEGER NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_doc_sequences PRIMARY KEY (id), 
	CONSTRAINT uq_doc_sequences_company_id_prefix_year UNIQUE (company_id, prefix, year), 
	CONSTRAINT fk_doc_sequences_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_doc_sequences_company_id ON doc_sequences (company_id);

CREATE TABLE status_history (
	company_id INTEGER NOT NULL, 
	doc_type VARCHAR(40) NOT NULL, 
	doc_id INTEGER NOT NULL, 
	from_status VARCHAR(30), 
	to_status VARCHAR(30) NOT NULL, 
	note VARCHAR(500), 
	user_id INTEGER, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_status_history PRIMARY KEY (id), 
	CONSTRAINT fk_status_history_company_id FOREIGN KEY(company_id) REFERENCES companies (id), 
	CONSTRAINT fk_status_history_user_id FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_status_history_company_id ON status_history (company_id);

CREATE INDEX ix_status_doc ON status_history (doc_type, doc_id);

CREATE INDEX ix_status_history_user_id ON status_history (user_id);

CREATE TABLE notifications (
	company_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	body VARCHAR(500), 
	tone VARCHAR(12) NOT NULL, 
	link VARCHAR(200), 
	read_at TIMESTAMP WITH TIME ZONE, 
	dedupe VARCHAR(120), 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_notifications PRIMARY KEY (id), 
	CONSTRAINT fk_notifications_company_id FOREIGN KEY(company_id) REFERENCES companies (id), 
	CONSTRAINT fk_notifications_user_id FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_notifications_user_id ON notifications (user_id);

CREATE INDEX ix_notifications_dedupe ON notifications (dedupe);

CREATE INDEX ix_notifications_company_id ON notifications (company_id);

CREATE TABLE outbox_messages (
	company_id INTEGER, 
	channel VARCHAR(20) NOT NULL, 
	to_address VARCHAR(200) NOT NULL, 
	subject VARCHAR(300), 
	body TEXT, 
	status VARCHAR(30) NOT NULL, 
	attempts INTEGER NOT NULL, 
	next_try_at TIMESTAMP WITH TIME ZONE, 
	error VARCHAR(500), 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_outbox_messages PRIMARY KEY (id), 
	CONSTRAINT fk_outbox_messages_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_outbox_messages_status ON outbox_messages (status);

CREATE INDEX ix_outbox_messages_company_id ON outbox_messages (company_id);

CREATE TABLE approval_rules (
	doc_type VARCHAR(40) NOT NULL, 
	level INTEGER NOT NULL, 
	min_value NUMERIC(16, 2) NOT NULL, 
	role_id INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_approval_rules PRIMARY KEY (id), 
	CONSTRAINT fk_approval_rules_role_id FOREIGN KEY(role_id) REFERENCES roles (id), 
	CONSTRAINT fk_approval_rules_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_approval_rules_doc_type ON approval_rules (doc_type);

CREATE INDEX ix_approval_rules_company_id ON approval_rules (company_id);

CREATE INDEX ix_approval_rules_role_id ON approval_rules (role_id);

CREATE TABLE approval_requests (
	doc_type VARCHAR(40) NOT NULL, 
	doc_id INTEGER NOT NULL, 
	doc_no VARCHAR(40), 
	title VARCHAR(300), 
	amount NUMERIC(16, 2) NOT NULL, 
	level INTEGER NOT NULL, 
	role_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	requested_by INTEGER NOT NULL, 
	decided_by INTEGER, 
	decided_at TIMESTAMP WITH TIME ZONE, 
	reason VARCHAR(500), 
	escalated_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_approval_requests PRIMARY KEY (id), 
	CONSTRAINT fk_approval_requests_role_id FOREIGN KEY(role_id) REFERENCES roles (id), 
	CONSTRAINT fk_approval_requests_requested_by FOREIGN KEY(requested_by) REFERENCES users (id), 
	CONSTRAINT fk_approval_requests_decided_by FOREIGN KEY(decided_by) REFERENCES users (id), 
	CONSTRAINT fk_approval_requests_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_approval_requests_status ON approval_requests (status);

CREATE INDEX ix_approval_requests_company_id ON approval_requests (company_id);

CREATE INDEX ix_approval_requests_requested_by ON approval_requests (requested_by);

CREATE INDEX ix_approval_requests_role_id ON approval_requests (role_id);

CREATE INDEX ix_approval_requests_decided_by ON approval_requests (decided_by);

CREATE INDEX ix_approval_doc ON approval_requests (doc_type, doc_id);

CREATE TABLE approval_delegations (
	from_user_id INTEGER NOT NULL, 
	to_user_id INTEGER NOT NULL, 
	starts_on DATE NOT NULL, 
	ends_on DATE NOT NULL, 
	reason VARCHAR(300), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_approval_delegations PRIMARY KEY (id), 
	CONSTRAINT fk_approval_delegations_from_user_id FOREIGN KEY(from_user_id) REFERENCES users (id), 
	CONSTRAINT fk_approval_delegations_to_user_id FOREIGN KEY(to_user_id) REFERENCES users (id), 
	CONSTRAINT fk_approval_delegations_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_approval_delegations_to_user_id ON approval_delegations (to_user_id);

CREATE INDEX ix_approval_delegations_from_user_id ON approval_delegations (from_user_id);

CREATE INDEX ix_approval_delegations_company_id ON approval_delegations (company_id);

CREATE TABLE products (
	sku VARCHAR(40) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT, 
	category_id INTEGER, 
	brand VARCHAR(80), 
	model VARCHAR(80), 
	attributes JSONB NOT NULL, 
	unit_id INTEGER NOT NULL, 
	purchase_unit_id INTEGER, 
	purchase_factor NUMERIC(16, 4) NOT NULL, 
	barcode VARCHAR(60), 
	hsn VARCHAR(12), 
	tax_rate NUMERIC(5, 2) NOT NULL, 
	list_price NUMERIC(16, 2) NOT NULL, 
	max_discount NUMERIC(5, 2) NOT NULL, 
	standard_cost NUMERIC(16, 2) NOT NULL, 
	track_batch BOOLEAN NOT NULL, 
	track_serial BOOLEAN NOT NULL, 
	track_expiry BOOLEAN NOT NULL, 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_products PRIMARY KEY (id), 
	CONSTRAINT ck_products_factor CHECK (purchase_factor > 0), 
	CONSTRAINT ck_products_tax CHECK (tax_rate >= 0 and tax_rate <= 100), 
	CONSTRAINT uq_products_sku UNIQUE (sku), 
	CONSTRAINT fk_products_category_id FOREIGN KEY(category_id) REFERENCES product_categories (id), 
	CONSTRAINT fk_products_unit_id FOREIGN KEY(unit_id) REFERENCES product_units (id), 
	CONSTRAINT fk_products_purchase_unit_id FOREIGN KEY(purchase_unit_id) REFERENCES product_units (id), 
	CONSTRAINT uq_products_barcode UNIQUE (barcode)
);

CREATE INDEX ix_products_brand ON products (brand);

CREATE INDEX ix_products_purchase_unit_id ON products (purchase_unit_id);

CREATE INDEX ix_products_category_id ON products (category_id);

CREATE INDEX ix_products_name ON products (name);

CREATE INDEX ix_products_unit_id ON products (unit_id);

CREATE TABLE price_lists (
	name VARCHAR(100) NOT NULL, 
	customer_category VARCHAR(40), 
	starts_on DATE, 
	ends_on DATE, 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_price_lists PRIMARY KEY (id), 
	CONSTRAINT fk_price_lists_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_price_lists_company_id ON price_lists (company_id);

CREATE TABLE customers (
	code VARCHAR(30) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	category VARCHAR(40), 
	gstin VARCHAR(20), 
	phone VARCHAR(30), 
	email VARCHAR(160), 
	state_code VARCHAR(4) NOT NULL, 
	city VARCHAR(80), 
	lat FLOAT, 
	lng FLOAT, 
	credit_limit NUMERIC(16, 2) NOT NULL, 
	payment_days INTEGER NOT NULL, 
	owner_id INTEGER, 
	active BOOLEAN NOT NULL, 
	notes TEXT, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_customers PRIMARY KEY (id), 
	CONSTRAINT uq_customers_company_id_code UNIQUE (company_id, code), 
	CONSTRAINT fk_customers_owner_id FOREIGN KEY(owner_id) REFERENCES users (id), 
	CONSTRAINT fk_customers_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_customers_phone ON customers (phone);

CREATE INDEX ix_customers_owner_id ON customers (owner_id);

CREATE INDEX ix_customers_company_id ON customers (company_id);

CREATE INDEX ix_customers_name ON customers (name);

CREATE TABLE lead_sources (
	name VARCHAR(80) NOT NULL, 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_lead_sources PRIMARY KEY (id), 
	CONSTRAINT uq_lead_sources_company_id_name UNIQUE (company_id, name), 
	CONSTRAINT fk_lead_sources_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_lead_sources_company_id ON lead_sources (company_id);

CREATE TABLE pipeline_stages (
	name VARCHAR(60) NOT NULL, 
	position INTEGER NOT NULL, 
	probability INTEGER NOT NULL, 
	kind VARCHAR(6) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_pipeline_stages PRIMARY KEY (id), 
	CONSTRAINT uq_pipeline_stages_company_id_name UNIQUE (company_id, name), 
	CONSTRAINT fk_pipeline_stages_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_pipeline_stages_company_id ON pipeline_stages (company_id);

CREATE TABLE incentive_rules (
	name VARCHAR(120) NOT NULL, 
	min_achievement NUMERIC(6, 2) NOT NULL, 
	rate_pct NUMERIC(6, 3) NOT NULL, 
	fixed_amount NUMERIC(16, 2) NOT NULL, 
	active BOOLEAN NOT NULL, 
	approved_by INTEGER, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_incentive_rules PRIMARY KEY (id), 
	CONSTRAINT fk_incentive_rules_approved_by FOREIGN KEY(approved_by) REFERENCES users (id), 
	CONSTRAINT fk_incentive_rules_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_incentive_rules_company_id ON incentive_rules (company_id);

CREATE INDEX ix_incentive_rules_approved_by ON incentive_rules (approved_by);

CREATE TABLE suppliers (
	code VARCHAR(30) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	gstin VARCHAR(20), 
	contact VARCHAR(120), 
	phone VARCHAR(30), 
	email VARCHAR(160), 
	address VARCHAR(400), 
	state_code VARCHAR(4) NOT NULL, 
	payment_days INTEGER NOT NULL, 
	credit_limit NUMERIC(16, 2) NOT NULL, 
	bank_name VARCHAR(100), 
	bank_account VARCHAR(40), 
	bank_ifsc VARCHAR(20), 
	approved BOOLEAN NOT NULL, 
	preferred BOOLEAN NOT NULL, 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_suppliers PRIMARY KEY (id), 
	CONSTRAINT uq_suppliers_company_id_code UNIQUE (company_id, code), 
	CONSTRAINT fk_suppliers_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_suppliers_company_id ON suppliers (company_id);

CREATE INDEX ix_suppliers_name ON suppliers (name);

CREATE TABLE journal_entries (
	no VARCHAR(40) NOT NULL, 
	entry_on DATE NOT NULL, 
	memo VARCHAR(300), 
	ref_type VARCHAR(40) NOT NULL, 
	ref_id INTEGER NOT NULL, 
	ref_no VARCHAR(40), 
	key VARCHAR(120) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_journal_entries PRIMARY KEY (id), 
	CONSTRAINT uq_journal_entries_key UNIQUE (key), 
	CONSTRAINT fk_journal_entries_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_journal_entries_company_id ON journal_entries (company_id);

CREATE TABLE employee_profiles (
	user_id INTEGER NOT NULL, 
	role_id INTEGER NOT NULL, 
	team_id INTEGER, 
	branch_id INTEGER, 
	department_id INTEGER, 
	manager_id INTEGER, 
	supplier_id INTEGER, 
	warehouse_ids JSONB NOT NULL, 
	code VARCHAR(20), 
	title VARCHAR(100), 
	location_consent_at TIMESTAMP WITH TIME ZONE, 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_employee_profiles PRIMARY KEY (id), 
	CONSTRAINT uq_employee_profiles_company_id_user_id UNIQUE (company_id, user_id), 
	CONSTRAINT fk_employee_profiles_user_id FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT fk_employee_profiles_role_id FOREIGN KEY(role_id) REFERENCES roles (id), 
	CONSTRAINT fk_employee_profiles_team_id FOREIGN KEY(team_id) REFERENCES teams (id), 
	CONSTRAINT fk_employee_profiles_branch_id FOREIGN KEY(branch_id) REFERENCES branches (id), 
	CONSTRAINT fk_employee_profiles_department_id FOREIGN KEY(department_id) REFERENCES departments (id), 
	CONSTRAINT fk_employee_profiles_manager_id FOREIGN KEY(manager_id) REFERENCES users (id), 
	CONSTRAINT fk_employee_profiles_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_employee_profiles_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_employee_profiles_branch_id ON employee_profiles (branch_id);

CREATE INDEX ix_employee_profiles_department_id ON employee_profiles (department_id);

CREATE INDEX ix_employee_profiles_manager_id ON employee_profiles (manager_id);

CREATE INDEX ix_employee_profiles_company_id ON employee_profiles (company_id);

CREATE INDEX ix_employee_profiles_role_id ON employee_profiles (role_id);

CREATE INDEX ix_employee_profiles_team_id ON employee_profiles (team_id);

CREATE INDEX ix_employee_profiles_supplier_id ON employee_profiles (supplier_id);

CREATE INDEX ix_employee_profiles_user_id ON employee_profiles (user_id);

CREATE TABLE attachments (
	entity VARCHAR(40) NOT NULL, 
	entity_id INTEGER NOT NULL, 
	kind VARCHAR(60), 
	filename VARCHAR(255) NOT NULL, 
	path VARCHAR(300) NOT NULL, 
	mime VARCHAR(120), 
	size BIGINT NOT NULL, 
	supplier_id INTEGER, 
	expires_on DATE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_attachments PRIMARY KEY (id), 
	CONSTRAINT fk_attachments_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_attachments_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_attachments_supplier_id ON attachments (supplier_id);

CREATE INDEX ix_attachment_entity ON attachments (entity, entity_id);

CREATE INDEX ix_attachments_company_id ON attachments (company_id);

CREATE TABLE price_list_items (
	price_list_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	min_qty NUMERIC(16, 3) NOT NULL, 
	price NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_price_list_items PRIMARY KEY (id), 
	CONSTRAINT uq_price_list_items_price_list_id_product_id_min_qty UNIQUE (price_list_id, product_id, min_qty), 
	CONSTRAINT fk_price_list_items_price_list_id FOREIGN KEY(price_list_id) REFERENCES price_lists (id), 
	CONSTRAINT fk_price_list_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_price_list_items_price_list_id ON price_list_items (price_list_id);

CREATE INDEX ix_price_list_items_product_id ON price_list_items (product_id);

CREATE TABLE warehouses (
	branch_id INTEGER, 
	code VARCHAR(12) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	address VARCHAR(400), 
	contact VARCHAR(120), 
	manager_id INTEGER, 
	capacity NUMERIC(16, 3), 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_warehouses PRIMARY KEY (id), 
	CONSTRAINT uq_warehouses_company_id_code UNIQUE (company_id, code), 
	CONSTRAINT fk_warehouses_branch_id FOREIGN KEY(branch_id) REFERENCES branches (id), 
	CONSTRAINT fk_warehouses_manager_id FOREIGN KEY(manager_id) REFERENCES users (id), 
	CONSTRAINT fk_warehouses_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_warehouses_company_id ON warehouses (company_id);

CREATE INDEX ix_warehouses_manager_id ON warehouses (manager_id);

CREATE INDEX ix_warehouses_branch_id ON warehouses (branch_id);

CREATE TABLE customer_contacts (
	customer_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	title VARCHAR(80), 
	phone VARCHAR(30), 
	email VARCHAR(160), 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_customer_contacts PRIMARY KEY (id), 
	CONSTRAINT fk_customer_contacts_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id)
);

CREATE INDEX ix_customer_contacts_customer_id ON customer_contacts (customer_id);

CREATE TABLE customer_addresses (
	customer_id INTEGER NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	line VARCHAR(400) NOT NULL, 
	city VARCHAR(80), 
	state_code VARCHAR(4), 
	pincode VARCHAR(10), 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_customer_addresses PRIMARY KEY (id), 
	CONSTRAINT fk_customer_addresses_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id)
);

CREATE INDEX ix_customer_addresses_customer_id ON customer_addresses (customer_id);

CREATE TABLE leads (
	no VARCHAR(30) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	company_name VARCHAR(200), 
	phone VARCHAR(30), 
	email VARCHAR(160), 
	city VARCHAR(80), 
	source_id INTEGER, 
	interest VARCHAR(300), 
	product_id INTEGER, 
	expected_value NUMERIC(16, 2) NOT NULL, 
	priority VARCHAR(10) NOT NULL, 
	urgency VARCHAR(20), 
	owner_id INTEGER, 
	status VARCHAR(30) NOT NULL, 
	lost_reason VARCHAR(300), 
	next_followup_on DATE, 
	first_contact_at TIMESTAMP WITH TIME ZONE, 
	customer_id INTEGER, 
	converted_at TIMESTAMP WITH TIME ZONE, 
	remarks TEXT, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_leads PRIMARY KEY (id), 
	CONSTRAINT fk_leads_source_id FOREIGN KEY(source_id) REFERENCES lead_sources (id), 
	CONSTRAINT fk_leads_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_leads_owner_id FOREIGN KEY(owner_id) REFERENCES users (id), 
	CONSTRAINT fk_leads_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_leads_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_leads_no ON leads (no);

CREATE INDEX ix_leads_status ON leads (status);

CREATE INDEX ix_leads_email ON leads (email);

CREATE INDEX ix_leads_phone ON leads (phone);

CREATE INDEX ix_leads_source_id ON leads (source_id);

CREATE INDEX ix_leads_company_id ON leads (company_id);

CREATE INDEX ix_leads_customer_id ON leads (customer_id);

CREATE INDEX ix_leads_product_id ON leads (product_id);

CREATE INDEX ix_leads_owner_id ON leads (owner_id);

CREATE TABLE sales_targets (
	user_id INTEGER, 
	team_id INTEGER, 
	product_id INTEGER, 
	metric VARCHAR(20) NOT NULL, 
	starts_on DATE NOT NULL, 
	ends_on DATE NOT NULL, 
	target NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_sales_targets PRIMARY KEY (id), 
	CONSTRAINT fk_sales_targets_user_id FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT fk_sales_targets_team_id FOREIGN KEY(team_id) REFERENCES teams (id), 
	CONSTRAINT fk_sales_targets_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_sales_targets_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_sales_targets_user_id ON sales_targets (user_id);

CREATE INDEX ix_sales_targets_team_id ON sales_targets (team_id);

CREATE INDEX ix_sales_targets_product_id ON sales_targets (product_id);

CREATE INDEX ix_sales_targets_company_id ON sales_targets (company_id);

CREATE TABLE stock_batches (
	product_id INTEGER NOT NULL, 
	batch_no VARCHAR(60) NOT NULL, 
	made_on DATE, 
	expires_on DATE, 
	warranty_ref VARCHAR(80), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_stock_batches PRIMARY KEY (id), 
	CONSTRAINT uq_stock_batches_company_id_product_id_batch_no UNIQUE (company_id, product_id, batch_no), 
	CONSTRAINT fk_stock_batches_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_stock_batches_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_stock_batches_product_id ON stock_batches (product_id);

CREATE INDEX ix_stock_batches_company_id ON stock_batches (company_id);

CREATE TABLE supplier_change_requests (
	supplier_id INTEGER NOT NULL, 
	changes JSONB NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	decided_by INTEGER, 
	reason VARCHAR(300), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_supplier_change_requests PRIMARY KEY (id), 
	CONSTRAINT fk_supplier_change_requests_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_supplier_change_requests_decided_by FOREIGN KEY(decided_by) REFERENCES users (id), 
	CONSTRAINT fk_supplier_change_requests_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_supplier_change_requests_supplier_id ON supplier_change_requests (supplier_id);

CREATE INDEX ix_supplier_change_requests_company_id ON supplier_change_requests (company_id);

CREATE INDEX ix_supplier_change_requests_decided_by ON supplier_change_requests (decided_by);

CREATE INDEX ix_supplier_change_requests_status ON supplier_change_requests (status);

CREATE TABLE supplier_products (
	supplier_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	supplier_sku VARCHAR(60), 
	rate NUMERIC(16, 2) NOT NULL, 
	min_order NUMERIC(16, 3) NOT NULL, 
	lead_days INTEGER NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_supplier_products PRIMARY KEY (id), 
	CONSTRAINT uq_supplier_products_supplier_id_product_id UNIQUE (supplier_id, product_id), 
	CONSTRAINT fk_supplier_products_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_supplier_products_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_supplier_products_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_supplier_products_product_id ON supplier_products (product_id);

CREATE INDEX ix_supplier_products_company_id ON supplier_products (company_id);

CREATE INDEX ix_supplier_products_supplier_id ON supplier_products (supplier_id);

CREATE TABLE supplier_messages (
	supplier_id INTEGER NOT NULL, 
	doc_type VARCHAR(20) NOT NULL, 
	doc_id INTEGER NOT NULL, 
	from_supplier BOOLEAN NOT NULL, 
	body VARCHAR(1000) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_supplier_messages PRIMARY KEY (id), 
	CONSTRAINT fk_supplier_messages_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_supplier_messages_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_supplier_messages_supplier_id ON supplier_messages (supplier_id);

CREATE INDEX ix_supplier_messages_company_id ON supplier_messages (company_id);

CREATE TABLE supplier_evaluations (
	supplier_id INTEGER NOT NULL, 
	on_day DATE NOT NULL, 
	on_time_pct NUMERIC(6, 2), 
	quality_pct NUMERIC(6, 2), 
	response_pct NUMERIC(6, 2), 
	score NUMERIC(6, 2), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_supplier_evaluations PRIMARY KEY (id), 
	CONSTRAINT uq_supplier_evaluations_supplier_id_on_day UNIQUE (supplier_id, on_day), 
	CONSTRAINT fk_supplier_evaluations_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_supplier_evaluations_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_supplier_evaluations_supplier_id ON supplier_evaluations (supplier_id);

CREATE INDEX ix_supplier_evaluations_company_id ON supplier_evaluations (company_id);

CREATE TABLE receipts (
	no VARCHAR(40) NOT NULL, 
	customer_id INTEGER NOT NULL, 
	received_on DATE NOT NULL, 
	method VARCHAR(20) NOT NULL, 
	reference VARCHAR(80), 
	amount NUMERIC(16, 2) NOT NULL, 
	discount NUMERIC(16, 2) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_receipts PRIMARY KEY (id), 
	CONSTRAINT fk_receipts_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_receipts_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_receipts_status ON receipts (status);

CREATE INDEX ix_receipts_company_id ON receipts (company_id);

CREATE INDEX ix_receipts_customer_id ON receipts (customer_id);

CREATE TABLE journal_lines (
	entry_id INTEGER NOT NULL, 
	account VARCHAR(40) NOT NULL, 
	party VARCHAR(200), 
	debit NUMERIC(16, 2) NOT NULL, 
	credit NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_journal_lines PRIMARY KEY (id), 
	CONSTRAINT ck_journal_lines_one_side CHECK (debit >= 0 and credit >= 0 and (debit = 0 or credit = 0)), 
	CONSTRAINT fk_journal_lines_entry_id FOREIGN KEY(entry_id) REFERENCES journal_entries (id)
);

CREATE INDEX ix_journal_lines_entry_id ON journal_lines (entry_id);

CREATE INDEX ix_journal_lines_account ON journal_lines (account);

CREATE TABLE warehouse_locations (
	warehouse_id INTEGER NOT NULL, 
	parent_id INTEGER, 
	kind VARCHAR(10) NOT NULL, 
	code VARCHAR(40) NOT NULL, 
	capacity NUMERIC(16, 3), 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_warehouse_locations PRIMARY KEY (id), 
	CONSTRAINT uq_warehouse_locations_warehouse_id_code UNIQUE (warehouse_id, code), 
	CONSTRAINT fk_warehouse_locations_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_warehouse_locations_parent_id FOREIGN KEY(parent_id) REFERENCES warehouse_locations (id), 
	CONSTRAINT fk_warehouse_locations_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_warehouse_locations_parent_id ON warehouse_locations (parent_id);

CREATE INDEX ix_warehouse_locations_warehouse_id ON warehouse_locations (warehouse_id);

CREATE INDEX ix_warehouse_locations_company_id ON warehouse_locations (company_id);

CREATE TABLE reorder_rules (
	product_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	min_stock NUMERIC(16, 3) NOT NULL, 
	max_stock NUMERIC(16, 3) NOT NULL, 
	reorder_level NUMERIC(16, 3) NOT NULL, 
	safety_stock NUMERIC(16, 3) NOT NULL, 
	reorder_qty NUMERIC(16, 3) NOT NULL, 
	lead_days INTEGER NOT NULL, 
	preferred_supplier_id INTEGER, 
	active BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_reorder_rules PRIMARY KEY (id), 
	CONSTRAINT uq_reorder_rules_product_id_warehouse_id UNIQUE (product_id, warehouse_id), 
	CONSTRAINT fk_reorder_rules_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_reorder_rules_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_reorder_rules_preferred_supplier_id FOREIGN KEY(preferred_supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_reorder_rules_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_reorder_rules_product_id ON reorder_rules (product_id);

CREATE INDEX ix_reorder_rules_company_id ON reorder_rules (company_id);

CREATE INDEX ix_reorder_rules_preferred_supplier_id ON reorder_rules (preferred_supplier_id);

CREATE INDEX ix_reorder_rules_warehouse_id ON reorder_rules (warehouse_id);

CREATE TABLE lead_assignments (
	lead_id INTEGER NOT NULL, 
	from_user_id INTEGER, 
	to_user_id INTEGER, 
	reason VARCHAR(300), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_lead_assignments PRIMARY KEY (id), 
	CONSTRAINT fk_lead_assignments_lead_id FOREIGN KEY(lead_id) REFERENCES leads (id), 
	CONSTRAINT fk_lead_assignments_from_user_id FOREIGN KEY(from_user_id) REFERENCES users (id), 
	CONSTRAINT fk_lead_assignments_to_user_id FOREIGN KEY(to_user_id) REFERENCES users (id), 
	CONSTRAINT fk_lead_assignments_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_lead_assignments_lead_id ON lead_assignments (lead_id);

CREATE INDEX ix_lead_assignments_company_id ON lead_assignments (company_id);

CREATE INDEX ix_lead_assignments_from_user_id ON lead_assignments (from_user_id);

CREATE INDEX ix_lead_assignments_to_user_id ON lead_assignments (to_user_id);

CREATE TABLE opportunities (
	no VARCHAR(30) NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	customer_id INTEGER NOT NULL, 
	lead_id INTEGER, 
	stage_id INTEGER NOT NULL, 
	value NUMERIC(16, 2) NOT NULL, 
	probability INTEGER NOT NULL, 
	expected_close_on DATE, 
	owner_id INTEGER, 
	product_id INTEGER, 
	competitor VARCHAR(120), 
	next_action VARCHAR(300), 
	close_reason VARCHAR(300), 
	closed_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_opportunities PRIMARY KEY (id), 
	CONSTRAINT fk_opportunities_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_opportunities_lead_id FOREIGN KEY(lead_id) REFERENCES leads (id), 
	CONSTRAINT fk_opportunities_stage_id FOREIGN KEY(stage_id) REFERENCES pipeline_stages (id), 
	CONSTRAINT fk_opportunities_owner_id FOREIGN KEY(owner_id) REFERENCES users (id), 
	CONSTRAINT fk_opportunities_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_opportunities_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_opportunities_owner_id ON opportunities (owner_id);

CREATE INDEX ix_opportunities_product_id ON opportunities (product_id);

CREATE INDEX ix_opportunities_customer_id ON opportunities (customer_id);

CREATE INDEX ix_opportunities_stage_id ON opportunities (stage_id);

CREATE INDEX ix_opportunities_company_id ON opportunities (company_id);

CREATE INDEX ix_opportunities_lead_id ON opportunities (lead_id);

CREATE TABLE field_visits (
	no VARCHAR(30) NOT NULL, 
	customer_id INTEGER, 
	lead_id INTEGER, 
	user_id INTEGER NOT NULL, 
	planned_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	purpose VARCHAR(300), 
	route_order INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	in_at TIMESTAMP WITH TIME ZONE, 
	in_lat FLOAT, 
	in_lng FLOAT, 
	in_accuracy FLOAT, 
	distance_m FLOAT, 
	out_at TIMESTAMP WITH TIME ZONE, 
	out_lat FLOAT, 
	out_lng FLOAT, 
	outcome VARCHAR(40), 
	notes TEXT, 
	feedback TEXT, 
	fail_reason VARCHAR(300), 
	next_followup_on DATE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_field_visits PRIMARY KEY (id), 
	CONSTRAINT fk_field_visits_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_field_visits_lead_id FOREIGN KEY(lead_id) REFERENCES leads (id), 
	CONSTRAINT fk_field_visits_user_id FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT fk_field_visits_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_field_visits_customer_id ON field_visits (customer_id);

CREATE INDEX ix_field_visits_company_id ON field_visits (company_id);

CREATE INDEX ix_field_visits_status ON field_visits (status);

CREATE INDEX ix_field_visits_lead_id ON field_visits (lead_id);

CREATE INDEX ix_field_visits_user_id ON field_visits (user_id);

CREATE TABLE incentive_runs (
	no VARCHAR(40) NOT NULL, 
	user_id INTEGER NOT NULL, 
	target_id INTEGER NOT NULL, 
	rule_id INTEGER NOT NULL, 
	achieved NUMERIC(16, 2) NOT NULL, 
	achievement_pct NUMERIC(8, 2) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_incentive_runs PRIMARY KEY (id), 
	CONSTRAINT uq_incentive_runs_target_id_user_id UNIQUE (target_id, user_id), 
	CONSTRAINT fk_incentive_runs_user_id FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT fk_incentive_runs_target_id FOREIGN KEY(target_id) REFERENCES sales_targets (id), 
	CONSTRAINT fk_incentive_runs_rule_id FOREIGN KEY(rule_id) REFERENCES incentive_rules (id), 
	CONSTRAINT fk_incentive_runs_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_incentive_runs_rule_id ON incentive_runs (rule_id);

CREATE INDEX ix_incentive_runs_target_id ON incentive_runs (target_id);

CREATE INDEX ix_incentive_runs_status ON incentive_runs (status);

CREATE INDEX ix_incentive_runs_company_id ON incentive_runs (company_id);

CREATE INDEX ix_incentive_runs_user_id ON incentive_runs (user_id);

CREATE TABLE stock_balances (
	warehouse_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	on_hand NUMERIC(16, 3) NOT NULL, 
	reserved NUMERIC(16, 3) NOT NULL, 
	blocked NUMERIC(16, 3) NOT NULL, 
	damaged NUMERIC(16, 3) NOT NULL, 
	in_transit NUMERIC(16, 3) NOT NULL, 
	value NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_stock_balances PRIMARY KEY (id), 
	CONSTRAINT uq_stock_balances_warehouse_id_product_id UNIQUE (warehouse_id, product_id), 
	CONSTRAINT ck_stock_balances_positive CHECK (on_hand >= 0 and reserved >= 0 and blocked >= 0 and damaged >= 0 and in_transit >= 0), 
	CONSTRAINT ck_stock_balances_held CHECK (reserved + blocked <= on_hand), 
	CONSTRAINT fk_stock_balances_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_stock_balances_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_stock_balances_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_stock_balances_warehouse_id ON stock_balances (warehouse_id);

CREATE INDEX ix_stock_balances_company_id ON stock_balances (company_id);

CREATE INDEX ix_stock_balances_product_id ON stock_balances (product_id);

CREATE TABLE stock_transfers (
	no VARCHAR(40) NOT NULL, 
	from_warehouse_id INTEGER NOT NULL, 
	to_warehouse_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	reason VARCHAR(300), 
	dispatched_at TIMESTAMP WITH TIME ZONE, 
	received_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_stock_transfers PRIMARY KEY (id), 
	CONSTRAINT ck_stock_transfers_different CHECK (from_warehouse_id <> to_warehouse_id), 
	CONSTRAINT fk_stock_transfers_from_warehouse_id FOREIGN KEY(from_warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_stock_transfers_to_warehouse_id FOREIGN KEY(to_warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_stock_transfers_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_stock_transfers_to_warehouse_id ON stock_transfers (to_warehouse_id);

CREATE INDEX ix_stock_transfers_from_warehouse_id ON stock_transfers (from_warehouse_id);

CREATE INDEX ix_stock_transfers_status ON stock_transfers (status);

CREATE INDEX ix_stock_transfers_company_id ON stock_transfers (company_id);

CREATE TABLE stock_audits (
	no VARCHAR(40) NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	assigned_to INTEGER, 
	status VARCHAR(30) NOT NULL, 
	scope VARCHAR(200), 
	round_no INTEGER NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_stock_audits PRIMARY KEY (id), 
	CONSTRAINT fk_stock_audits_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_stock_audits_assigned_to FOREIGN KEY(assigned_to) REFERENCES users (id), 
	CONSTRAINT fk_stock_audits_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_stock_audits_warehouse_id ON stock_audits (warehouse_id);

CREATE INDEX ix_stock_audits_assigned_to ON stock_audits (assigned_to);

CREATE INDEX ix_stock_audits_status ON stock_audits (status);

CREATE INDEX ix_stock_audits_company_id ON stock_audits (company_id);

CREATE TABLE inventory_valuation (
	company_id INTEGER NOT NULL, 
	on_day DATE NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	on_hand NUMERIC(16, 3) NOT NULL, 
	value NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_inventory_valuation PRIMARY KEY (id), 
	CONSTRAINT uq_inventory_valuation_on_day_warehouse_id_product_id UNIQUE (on_day, warehouse_id, product_id), 
	CONSTRAINT fk_inventory_valuation_company_id FOREIGN KEY(company_id) REFERENCES companies (id), 
	CONSTRAINT fk_inventory_valuation_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_inventory_valuation_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_inventory_valuation_warehouse_id ON inventory_valuation (warehouse_id);

CREATE INDEX ix_inventory_valuation_company_id ON inventory_valuation (company_id);

CREATE INDEX ix_inventory_valuation_product_id ON inventory_valuation (product_id);

CREATE TABLE warehouse_tasks (
	kind VARCHAR(20) NOT NULL, 
	title VARCHAR(300) NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	assigned_to INTEGER, 
	ref_type VARCHAR(40), 
	ref_id INTEGER, 
	due_at TIMESTAMP WITH TIME ZONE, 
	priority VARCHAR(10) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	done_at TIMESTAMP WITH TIME ZONE, 
	done_by INTEGER, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_warehouse_tasks PRIMARY KEY (id), 
	CONSTRAINT fk_warehouse_tasks_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_warehouse_tasks_assigned_to FOREIGN KEY(assigned_to) REFERENCES users (id), 
	CONSTRAINT fk_warehouse_tasks_done_by FOREIGN KEY(done_by) REFERENCES users (id), 
	CONSTRAINT fk_warehouse_tasks_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_warehouse_tasks_status ON warehouse_tasks (status);

CREATE INDEX ix_warehouse_tasks_warehouse_id ON warehouse_tasks (warehouse_id);

CREATE INDEX ix_warehouse_tasks_assigned_to ON warehouse_tasks (assigned_to);

CREATE INDEX ix_warehouse_tasks_done_by ON warehouse_tasks (done_by);

CREATE INDEX ix_warehouse_tasks_company_id ON warehouse_tasks (company_id);

CREATE TABLE activities (
	kind VARCHAR(20) NOT NULL, 
	subject VARCHAR(300) NOT NULL, 
	notes TEXT, 
	lead_id INTEGER, 
	customer_id INTEGER, 
	opportunity_id INTEGER, 
	owner_id INTEGER NOT NULL, 
	due_at TIMESTAMP WITH TIME ZONE, 
	priority VARCHAR(10) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	done_at TIMESTAMP WITH TIME ZONE, 
	outcome VARCHAR(500), 
	escalated_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_activities PRIMARY KEY (id), 
	CONSTRAINT fk_activities_lead_id FOREIGN KEY(lead_id) REFERENCES leads (id), 
	CONSTRAINT fk_activities_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_activities_opportunity_id FOREIGN KEY(opportunity_id) REFERENCES opportunities (id), 
	CONSTRAINT fk_activities_owner_id FOREIGN KEY(owner_id) REFERENCES users (id), 
	CONSTRAINT fk_activities_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_activities_owner_id ON activities (owner_id);

CREATE INDEX ix_activities_customer_id ON activities (customer_id);

CREATE INDEX ix_activities_status ON activities (status);

CREATE INDEX ix_activities_lead_id ON activities (lead_id);

CREATE INDEX ix_activities_company_id ON activities (company_id);

CREATE INDEX ix_activities_opportunity_id ON activities (opportunity_id);

CREATE TABLE quotations (
	no VARCHAR(40) NOT NULL, 
	revision INTEGER NOT NULL, 
	parent_id INTEGER, 
	customer_id INTEGER NOT NULL, 
	opportunity_id INTEGER, 
	owner_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	quote_on DATE NOT NULL, 
	valid_until DATE NOT NULL, 
	payment_terms VARCHAR(200), 
	delivery_terms VARCHAR(200), 
	notes TEXT, 
	subtotal NUMERIC(16, 2) NOT NULL, 
	discount NUMERIC(16, 2) NOT NULL, 
	tax NUMERIC(16, 2) NOT NULL, 
	total NUMERIC(16, 2) NOT NULL, 
	max_discount_pct NUMERIC(5, 2) NOT NULL, 
	sent_at TIMESTAMP WITH TIME ZONE, 
	decided_at TIMESTAMP WITH TIME ZONE, 
	reject_reason VARCHAR(300), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_quotations PRIMARY KEY (id), 
	CONSTRAINT uq_quotations_company_id_no_revision UNIQUE (company_id, no, revision), 
	CONSTRAINT fk_quotations_parent_id FOREIGN KEY(parent_id) REFERENCES quotations (id), 
	CONSTRAINT fk_quotations_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_quotations_opportunity_id FOREIGN KEY(opportunity_id) REFERENCES opportunities (id), 
	CONSTRAINT fk_quotations_owner_id FOREIGN KEY(owner_id) REFERENCES users (id), 
	CONSTRAINT fk_quotations_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_quotations_owner_id ON quotations (owner_id);

CREATE INDEX ix_quotations_status ON quotations (status);

CREATE INDEX ix_quotations_company_id ON quotations (company_id);

CREATE INDEX ix_quotations_customer_id ON quotations (customer_id);

CREATE INDEX ix_quotations_opportunity_id ON quotations (opportunity_id);

CREATE INDEX ix_quotations_parent_id ON quotations (parent_id);

CREATE TABLE stock_ledger (
	company_id INTEGER NOT NULL, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	location_id INTEGER, 
	product_id INTEGER NOT NULL, 
	batch_id INTEGER, 
	bucket VARCHAR(12) NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	unit_cost NUMERIC(16, 4) NOT NULL, 
	value NUMERIC(16, 2) NOT NULL, 
	balance_after NUMERIC(16, 3) NOT NULL, 
	ref_type VARCHAR(40) NOT NULL, 
	ref_id INTEGER NOT NULL, 
	ref_no VARCHAR(40) NOT NULL, 
	reason VARCHAR(300), 
	user_id INTEGER, 
	key VARCHAR(120) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_stock_ledger PRIMARY KEY (id), 
	CONSTRAINT fk_stock_ledger_company_id FOREIGN KEY(company_id) REFERENCES companies (id), 
	CONSTRAINT fk_stock_ledger_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_stock_ledger_location_id FOREIGN KEY(location_id) REFERENCES warehouse_locations (id), 
	CONSTRAINT fk_stock_ledger_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_stock_ledger_batch_id FOREIGN KEY(batch_id) REFERENCES stock_batches (id), 
	CONSTRAINT fk_stock_ledger_user_id FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT uq_stock_ledger_key UNIQUE (key)
);

CREATE INDEX ix_stock_ledger_product_id ON stock_ledger (product_id);

CREATE INDEX ix_stock_ledger_warehouse_id ON stock_ledger (warehouse_id);

CREATE INDEX ix_stock_ledger_kind ON stock_ledger (kind);

CREATE INDEX ix_ledger_ref ON stock_ledger (ref_type, ref_id);

CREATE INDEX ix_stock_ledger_company_id ON stock_ledger (company_id);

CREATE INDEX ix_stock_ledger_location_id ON stock_ledger (location_id);

CREATE INDEX ix_stock_ledger_batch_id ON stock_ledger (batch_id);

CREATE INDEX ix_stock_ledger_user_id ON stock_ledger (user_id);

CREATE INDEX ix_stock_ledger_at ON stock_ledger (at);

CREATE TABLE stock_lots (
	warehouse_id INTEGER NOT NULL, 
	location_id INTEGER, 
	product_id INTEGER NOT NULL, 
	batch_id INTEGER, 
	qty NUMERIC(16, 3) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_stock_lots PRIMARY KEY (id), 
	CONSTRAINT uq_stock_lots_warehouse_id_location_id_product_id_batch_id UNIQUE NULLS NOT DISTINCT (warehouse_id, location_id, product_id, batch_id), 
	CONSTRAINT ck_stock_lots_positive CHECK (qty >= 0), 
	CONSTRAINT fk_stock_lots_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_stock_lots_location_id FOREIGN KEY(location_id) REFERENCES warehouse_locations (id), 
	CONSTRAINT fk_stock_lots_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_stock_lots_batch_id FOREIGN KEY(batch_id) REFERENCES stock_batches (id), 
	CONSTRAINT fk_stock_lots_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_stock_lots_warehouse_id ON stock_lots (warehouse_id);

CREATE INDEX ix_stock_lots_batch_id ON stock_lots (batch_id);

CREATE INDEX ix_stock_lots_company_id ON stock_lots (company_id);

CREATE INDEX ix_stock_lots_location_id ON stock_lots (location_id);

CREATE INDEX ix_stock_lots_product_id ON stock_lots (product_id);

CREATE TABLE stock_transfer_items (
	transfer_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	received NUMERIC(16, 3) NOT NULL, 
	damaged NUMERIC(16, 3) NOT NULL, 
	short NUMERIC(16, 3) NOT NULL, 
	unit_cost NUMERIC(16, 4) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_stock_transfer_items PRIMARY KEY (id), 
	CONSTRAINT fk_stock_transfer_items_transfer_id FOREIGN KEY(transfer_id) REFERENCES stock_transfers (id), 
	CONSTRAINT fk_stock_transfer_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_stock_transfer_items_product_id ON stock_transfer_items (product_id);

CREATE INDEX ix_stock_transfer_items_transfer_id ON stock_transfer_items (transfer_id);

CREATE TABLE stock_adjustments (
	no VARCHAR(40) NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	reason VARCHAR(300) NOT NULL, 
	audit_id INTEGER, 
	amount NUMERIC(16, 2) NOT NULL, 
	posted_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_stock_adjustments PRIMARY KEY (id), 
	CONSTRAINT fk_stock_adjustments_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_stock_adjustments_audit_id FOREIGN KEY(audit_id) REFERENCES stock_audits (id), 
	CONSTRAINT fk_stock_adjustments_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_stock_adjustments_status ON stock_adjustments (status);

CREATE INDEX ix_stock_adjustments_audit_id ON stock_adjustments (audit_id);

CREATE INDEX ix_stock_adjustments_company_id ON stock_adjustments (company_id);

CREATE INDEX ix_stock_adjustments_warehouse_id ON stock_adjustments (warehouse_id);

CREATE TABLE stock_audit_items (
	audit_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	system_qty NUMERIC(16, 3) NOT NULL, 
	counted NUMERIC(16, 3), 
	first_count NUMERIC(16, 3), 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_stock_audit_items PRIMARY KEY (id), 
	CONSTRAINT fk_stock_audit_items_audit_id FOREIGN KEY(audit_id) REFERENCES stock_audits (id), 
	CONSTRAINT fk_stock_audit_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_stock_audit_items_audit_id ON stock_audit_items (audit_id);

CREATE INDEX ix_stock_audit_items_product_id ON stock_audit_items (product_id);

CREATE TABLE quotation_items (
	quotation_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	description VARCHAR(300), 
	id SERIAL NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	unit_price NUMERIC(16, 2) NOT NULL, 
	discount_pct NUMERIC(5, 2) NOT NULL, 
	tax_rate NUMERIC(5, 2) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	tax_amount NUMERIC(16, 2) NOT NULL, 
	CONSTRAINT pk_quotation_items PRIMARY KEY (id), 
	CONSTRAINT fk_quotation_items_quotation_id FOREIGN KEY(quotation_id) REFERENCES quotations (id), 
	CONSTRAINT fk_quotation_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_quotation_items_product_id ON quotation_items (product_id);

CREATE INDEX ix_quotation_items_quotation_id ON quotation_items (quotation_id);

CREATE TABLE sales_orders (
	no VARCHAR(40) NOT NULL, 
	quotation_id INTEGER, 
	customer_id INTEGER NOT NULL, 
	owner_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	order_on DATE NOT NULL, 
	deliver_by DATE, 
	delivery_address VARCHAR(400), 
	payment_terms VARCHAR(200), 
	customer_ref VARCHAR(60), 
	notes TEXT, 
	subtotal NUMERIC(16, 2) NOT NULL, 
	discount NUMERIC(16, 2) NOT NULL, 
	tax NUMERIC(16, 2) NOT NULL, 
	total NUMERIC(16, 2) NOT NULL, 
	max_discount_pct NUMERIC(5, 2) NOT NULL, 
	confirmed_at TIMESTAMP WITH TIME ZONE, 
	completed_at TIMESTAMP WITH TIME ZONE, 
	cancel_reason VARCHAR(300), 
	credit_override_by INTEGER, 
	credit_override_reason VARCHAR(300), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_sales_orders PRIMARY KEY (id), 
	CONSTRAINT uq_sales_orders_company_id_no UNIQUE (company_id, no), 
	CONSTRAINT fk_sales_orders_quotation_id FOREIGN KEY(quotation_id) REFERENCES quotations (id), 
	CONSTRAINT fk_sales_orders_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_sales_orders_owner_id FOREIGN KEY(owner_id) REFERENCES users (id), 
	CONSTRAINT fk_sales_orders_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_sales_orders_credit_override_by FOREIGN KEY(credit_override_by) REFERENCES users (id), 
	CONSTRAINT fk_sales_orders_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_sales_orders_status ON sales_orders (status);

CREATE INDEX ix_sales_orders_credit_override_by ON sales_orders (credit_override_by);

CREATE INDEX ix_sales_orders_company_id ON sales_orders (company_id);

CREATE INDEX ix_sales_orders_customer_id ON sales_orders (customer_id);

CREATE INDEX ix_sales_orders_warehouse_id ON sales_orders (warehouse_id);

CREATE INDEX ix_sales_orders_owner_id ON sales_orders (owner_id);

CREATE INDEX ix_sales_orders_quotation_id ON sales_orders (quotation_id);

CREATE TABLE stock_adjustment_items (
	adjustment_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	location_id INTEGER, 
	qty NUMERIC(16, 3) NOT NULL, 
	unit_cost NUMERIC(16, 4) NOT NULL, 
	batch_no VARCHAR(60), 
	expires_on DATE, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_stock_adjustment_items PRIMARY KEY (id), 
	CONSTRAINT fk_stock_adjustment_items_adjustment_id FOREIGN KEY(adjustment_id) REFERENCES stock_adjustments (id), 
	CONSTRAINT fk_stock_adjustment_items_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_stock_adjustment_items_location_id FOREIGN KEY(location_id) REFERENCES warehouse_locations (id)
);

CREATE INDEX ix_stock_adjustment_items_adjustment_id ON stock_adjustment_items (adjustment_id);

CREATE INDEX ix_stock_adjustment_items_location_id ON stock_adjustment_items (location_id);

CREATE INDEX ix_stock_adjustment_items_product_id ON stock_adjustment_items (product_id);

CREATE TABLE sales_order_items (
	order_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	reserved NUMERIC(16, 3) NOT NULL, 
	dispatched NUMERIC(16, 3) NOT NULL, 
	invoiced NUMERIC(16, 3) NOT NULL, 
	returned NUMERIC(16, 3) NOT NULL, 
	id SERIAL NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	unit_price NUMERIC(16, 2) NOT NULL, 
	discount_pct NUMERIC(5, 2) NOT NULL, 
	tax_rate NUMERIC(5, 2) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	tax_amount NUMERIC(16, 2) NOT NULL, 
	CONSTRAINT pk_sales_order_items PRIMARY KEY (id), 
	CONSTRAINT ck_sales_order_items_fulfil CHECK (reserved >= 0 and dispatched >= 0 and reserved + dispatched <= qty), 
	CONSTRAINT fk_sales_order_items_order_id FOREIGN KEY(order_id) REFERENCES sales_orders (id), 
	CONSTRAINT fk_sales_order_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_sales_order_items_product_id ON sales_order_items (product_id);

CREATE INDEX ix_sales_order_items_order_id ON sales_order_items (order_id);

CREATE TABLE picking_tasks (
	no VARCHAR(40) NOT NULL, 
	order_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	assigned_to INTEGER, 
	status VARCHAR(30) NOT NULL, 
	picked_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_picking_tasks PRIMARY KEY (id), 
	CONSTRAINT fk_picking_tasks_order_id FOREIGN KEY(order_id) REFERENCES sales_orders (id), 
	CONSTRAINT fk_picking_tasks_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_picking_tasks_assigned_to FOREIGN KEY(assigned_to) REFERENCES users (id), 
	CONSTRAINT fk_picking_tasks_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_picking_tasks_assigned_to ON picking_tasks (assigned_to);

CREATE INDEX ix_picking_tasks_company_id ON picking_tasks (company_id);

CREATE INDEX ix_picking_tasks_order_id ON picking_tasks (order_id);

CREATE INDEX ix_picking_tasks_status ON picking_tasks (status);

CREATE INDEX ix_picking_tasks_warehouse_id ON picking_tasks (warehouse_id);

CREATE TABLE purchase_requisitions (
	no VARCHAR(40) NOT NULL, 
	source VARCHAR(20) NOT NULL, 
	department_id INTEGER, 
	requested_by INTEGER, 
	assigned_to INTEGER, 
	warehouse_id INTEGER NOT NULL, 
	sales_order_id INTEGER, 
	preferred_supplier_id INTEGER, 
	required_on DATE, 
	priority VARCHAR(10) NOT NULL, 
	justification VARCHAR(500), 
	status VARCHAR(30) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	reject_reason VARCHAR(300), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_purchase_requisitions PRIMARY KEY (id), 
	CONSTRAINT fk_purchase_requisitions_department_id FOREIGN KEY(department_id) REFERENCES departments (id), 
	CONSTRAINT fk_purchase_requisitions_requested_by FOREIGN KEY(requested_by) REFERENCES users (id), 
	CONSTRAINT fk_purchase_requisitions_assigned_to FOREIGN KEY(assigned_to) REFERENCES users (id), 
	CONSTRAINT fk_purchase_requisitions_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_purchase_requisitions_sales_order_id FOREIGN KEY(sales_order_id) REFERENCES sales_orders (id), 
	CONSTRAINT fk_purchase_requisitions_preferred_supplier_id FOREIGN KEY(preferred_supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_purchase_requisitions_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_purchase_requisitions_status ON purchase_requisitions (status);

CREATE INDEX ix_purchase_requisitions_sales_order_id ON purchase_requisitions (sales_order_id);

CREATE INDEX ix_purchase_requisitions_requested_by ON purchase_requisitions (requested_by);

CREATE INDEX ix_purchase_requisitions_preferred_supplier_id ON purchase_requisitions (preferred_supplier_id);

CREATE INDEX ix_purchase_requisitions_assigned_to ON purchase_requisitions (assigned_to);

CREATE INDEX ix_purchase_requisitions_company_id ON purchase_requisitions (company_id);

CREATE INDEX ix_purchase_requisitions_department_id ON purchase_requisitions (department_id);

CREATE INDEX ix_purchase_requisitions_warehouse_id ON purchase_requisitions (warehouse_id);

CREATE TABLE stock_reservations (
	order_id INTEGER NOT NULL, 
	order_item_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	picked NUMERIC(16, 3) NOT NULL, 
	consumed NUMERIC(16, 3) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE, 
	release_reason VARCHAR(300), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_stock_reservations PRIMARY KEY (id), 
	CONSTRAINT ck_stock_reservations_order CHECK (consumed <= picked and picked <= qty), 
	CONSTRAINT fk_stock_reservations_order_id FOREIGN KEY(order_id) REFERENCES sales_orders (id), 
	CONSTRAINT fk_stock_reservations_order_item_id FOREIGN KEY(order_item_id) REFERENCES sales_order_items (id), 
	CONSTRAINT fk_stock_reservations_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_stock_reservations_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_stock_reservations_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_stock_reservations_order_id ON stock_reservations (order_id);

CREATE INDEX ix_stock_reservations_status ON stock_reservations (status);

CREATE INDEX ix_stock_reservations_warehouse_id ON stock_reservations (warehouse_id);

CREATE INDEX ix_stock_reservations_order_item_id ON stock_reservations (order_item_id);

CREATE INDEX ix_stock_reservations_product_id ON stock_reservations (product_id);

CREATE INDEX ix_stock_reservations_company_id ON stock_reservations (company_id);

CREATE TABLE packing_records (
	no VARCHAR(40) NOT NULL, 
	task_id INTEGER NOT NULL, 
	order_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	packages INTEGER NOT NULL, 
	weight_kg NUMERIC(16, 3), 
	notes VARCHAR(300), 
	status VARCHAR(30) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_packing_records PRIMARY KEY (id), 
	CONSTRAINT fk_packing_records_task_id FOREIGN KEY(task_id) REFERENCES picking_tasks (id), 
	CONSTRAINT fk_packing_records_order_id FOREIGN KEY(order_id) REFERENCES sales_orders (id), 
	CONSTRAINT fk_packing_records_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_packing_records_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_packing_records_warehouse_id ON packing_records (warehouse_id);

CREATE INDEX ix_packing_records_status ON packing_records (status);

CREATE INDEX ix_packing_records_order_id ON packing_records (order_id);

CREATE INDEX ix_packing_records_company_id ON packing_records (company_id);

CREATE UNIQUE INDEX ix_packing_records_task_id ON packing_records (task_id);

CREATE TABLE purchase_requisition_items (
	requisition_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	ordered NUMERIC(16, 3) NOT NULL, 
	est_rate NUMERIC(16, 2) NOT NULL, 
	sales_order_item_id INTEGER, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_purchase_requisition_items PRIMARY KEY (id), 
	CONSTRAINT fk_purchase_requisition_items_requisition_id FOREIGN KEY(requisition_id) REFERENCES purchase_requisitions (id), 
	CONSTRAINT fk_purchase_requisition_items_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_purchase_requisition_items_sales_order_item_id FOREIGN KEY(sales_order_item_id) REFERENCES sales_order_items (id)
);

CREATE INDEX ix_purchase_requisition_items_requisition_id ON purchase_requisition_items (requisition_id);

CREATE INDEX ix_purchase_requisition_items_sales_order_item_id ON purchase_requisition_items (sales_order_item_id);

CREATE INDEX ix_purchase_requisition_items_product_id ON purchase_requisition_items (product_id);

CREATE TABLE rfqs (
	no VARCHAR(40) NOT NULL, 
	requisition_id INTEGER, 
	warehouse_id INTEGER NOT NULL, 
	buyer_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	revision INTEGER NOT NULL, 
	respond_by DATE NOT NULL, 
	required_on DATE, 
	specs TEXT, 
	sent_at TIMESTAMP WITH TIME ZONE, 
	selected_quote_id INTEGER, 
	selection_reason VARCHAR(500), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_rfqs PRIMARY KEY (id), 
	CONSTRAINT fk_rfqs_requisition_id FOREIGN KEY(requisition_id) REFERENCES purchase_requisitions (id), 
	CONSTRAINT fk_rfqs_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_rfqs_buyer_id FOREIGN KEY(buyer_id) REFERENCES users (id), 
	CONSTRAINT fk_rfqs_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_rfqs_buyer_id ON rfqs (buyer_id);

CREATE INDEX ix_rfqs_requisition_id ON rfqs (requisition_id);

CREATE INDEX ix_rfqs_warehouse_id ON rfqs (warehouse_id);

CREATE INDEX ix_rfqs_company_id ON rfqs (company_id);

CREATE INDEX ix_rfqs_status ON rfqs (status);

CREATE TABLE sales_invoices (
	no VARCHAR(40) NOT NULL, 
	order_id INTEGER NOT NULL, 
	pack_id INTEGER, 
	customer_id INTEGER NOT NULL, 
	owner_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	invoice_on DATE NOT NULL, 
	due_on DATE NOT NULL, 
	subtotal NUMERIC(16, 2) NOT NULL, 
	cgst NUMERIC(16, 2) NOT NULL, 
	sgst NUMERIC(16, 2) NOT NULL, 
	igst NUMERIC(16, 2) NOT NULL, 
	total NUMERIC(16, 2) NOT NULL, 
	paid NUMERIC(16, 2) NOT NULL, 
	credited NUMERIC(16, 2) NOT NULL, 
	eway_no VARCHAR(20), 
	irn VARCHAR(80), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_sales_invoices PRIMARY KEY (id), 
	CONSTRAINT uq_sales_invoices_company_id_no UNIQUE (company_id, no), 
	CONSTRAINT ck_sales_invoices_settled CHECK (paid + credited <= total + 0.01), 
	CONSTRAINT fk_sales_invoices_order_id FOREIGN KEY(order_id) REFERENCES sales_orders (id), 
	CONSTRAINT fk_sales_invoices_pack_id FOREIGN KEY(pack_id) REFERENCES packing_records (id), 
	CONSTRAINT fk_sales_invoices_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_sales_invoices_owner_id FOREIGN KEY(owner_id) REFERENCES users (id), 
	CONSTRAINT fk_sales_invoices_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_sales_invoices_pack_id ON sales_invoices (pack_id);

CREATE INDEX ix_sales_invoices_status ON sales_invoices (status);

CREATE INDEX ix_sales_invoices_company_id ON sales_invoices (company_id);

CREATE INDEX ix_sales_invoices_customer_id ON sales_invoices (customer_id);

CREATE INDEX ix_sales_invoices_owner_id ON sales_invoices (owner_id);

CREATE INDEX ix_sales_invoices_order_id ON sales_invoices (order_id);

CREATE TABLE picking_items (
	task_id INTEGER NOT NULL, 
	reservation_id INTEGER NOT NULL, 
	order_item_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	picked NUMERIC(16, 3) NOT NULL, 
	serials JSONB NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_picking_items PRIMARY KEY (id), 
	CONSTRAINT fk_picking_items_task_id FOREIGN KEY(task_id) REFERENCES picking_tasks (id), 
	CONSTRAINT fk_picking_items_reservation_id FOREIGN KEY(reservation_id) REFERENCES stock_reservations (id), 
	CONSTRAINT fk_picking_items_order_item_id FOREIGN KEY(order_item_id) REFERENCES sales_order_items (id), 
	CONSTRAINT fk_picking_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_picking_items_reservation_id ON picking_items (reservation_id);

CREATE INDEX ix_picking_items_order_item_id ON picking_items (order_item_id);

CREATE INDEX ix_picking_items_product_id ON picking_items (product_id);

CREATE INDEX ix_picking_items_task_id ON picking_items (task_id);

CREATE TABLE rfq_items (
	rfq_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	specs VARCHAR(300), 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_rfq_items PRIMARY KEY (id), 
	CONSTRAINT fk_rfq_items_rfq_id FOREIGN KEY(rfq_id) REFERENCES rfqs (id), 
	CONSTRAINT fk_rfq_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_rfq_items_rfq_id ON rfq_items (rfq_id);

CREATE INDEX ix_rfq_items_product_id ON rfq_items (product_id);

CREATE TABLE rfq_suppliers (
	rfq_id INTEGER NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	viewed_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_rfq_suppliers PRIMARY KEY (id), 
	CONSTRAINT uq_rfq_suppliers_rfq_id_supplier_id UNIQUE (rfq_id, supplier_id), 
	CONSTRAINT fk_rfq_suppliers_rfq_id FOREIGN KEY(rfq_id) REFERENCES rfqs (id), 
	CONSTRAINT fk_rfq_suppliers_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id)
);

CREATE INDEX ix_rfq_suppliers_status ON rfq_suppliers (status);

CREATE INDEX ix_rfq_suppliers_rfq_id ON rfq_suppliers (rfq_id);

CREATE INDEX ix_rfq_suppliers_supplier_id ON rfq_suppliers (supplier_id);

CREATE TABLE supplier_quotations (
	no VARCHAR(40) NOT NULL, 
	rfq_id INTEGER NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	supplier_ref VARCHAR(60), 
	revision INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	freight NUMERIC(16, 2) NOT NULL, 
	other_charges NUMERIC(16, 2) NOT NULL, 
	delivery_days INTEGER NOT NULL, 
	payment_days INTEGER NOT NULL, 
	valid_until DATE, 
	warranty VARCHAR(200), 
	notes VARCHAR(500), 
	subtotal NUMERIC(16, 2) NOT NULL, 
	tax NUMERIC(16, 2) NOT NULL, 
	total NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_supplier_quotations PRIMARY KEY (id), 
	CONSTRAINT uq_supplier_quotations_rfq_id_supplier_id UNIQUE (rfq_id, supplier_id), 
	CONSTRAINT fk_supplier_quotations_rfq_id FOREIGN KEY(rfq_id) REFERENCES rfqs (id), 
	CONSTRAINT fk_supplier_quotations_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_supplier_quotations_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_supplier_quotations_supplier_id ON supplier_quotations (supplier_id);

CREATE INDEX ix_supplier_quotations_rfq_id ON supplier_quotations (rfq_id);

CREATE INDEX ix_supplier_quotations_company_id ON supplier_quotations (company_id);

CREATE INDEX ix_supplier_quotations_status ON supplier_quotations (status);

CREATE TABLE sales_invoice_items (
	invoice_id INTEGER NOT NULL, 
	order_item_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	id SERIAL NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	unit_price NUMERIC(16, 2) NOT NULL, 
	discount_pct NUMERIC(5, 2) NOT NULL, 
	tax_rate NUMERIC(5, 2) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	tax_amount NUMERIC(16, 2) NOT NULL, 
	CONSTRAINT pk_sales_invoice_items PRIMARY KEY (id), 
	CONSTRAINT fk_sales_invoice_items_invoice_id FOREIGN KEY(invoice_id) REFERENCES sales_invoices (id), 
	CONSTRAINT fk_sales_invoice_items_order_item_id FOREIGN KEY(order_item_id) REFERENCES sales_order_items (id), 
	CONSTRAINT fk_sales_invoice_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_sales_invoice_items_invoice_id ON sales_invoice_items (invoice_id);

CREATE INDEX ix_sales_invoice_items_product_id ON sales_invoice_items (product_id);

CREATE INDEX ix_sales_invoice_items_order_item_id ON sales_invoice_items (order_item_id);

CREATE TABLE sales_returns (
	no VARCHAR(40) NOT NULL, 
	invoice_id INTEGER NOT NULL, 
	customer_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	reason VARCHAR(300) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	posted_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_sales_returns PRIMARY KEY (id), 
	CONSTRAINT fk_sales_returns_invoice_id FOREIGN KEY(invoice_id) REFERENCES sales_invoices (id), 
	CONSTRAINT fk_sales_returns_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_sales_returns_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_sales_returns_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_sales_returns_status ON sales_returns (status);

CREATE INDEX ix_sales_returns_customer_id ON sales_returns (customer_id);

CREATE INDEX ix_sales_returns_company_id ON sales_returns (company_id);

CREATE INDEX ix_sales_returns_warehouse_id ON sales_returns (warehouse_id);

CREATE INDEX ix_sales_returns_invoice_id ON sales_returns (invoice_id);

CREATE TABLE collection_followups (
	customer_id INTEGER NOT NULL, 
	invoice_id INTEGER, 
	owner_id INTEGER NOT NULL, 
	channel VARCHAR(20) NOT NULL, 
	notes VARCHAR(500), 
	promise_on DATE, 
	promise_amount NUMERIC(16, 2), 
	next_on DATE, 
	status VARCHAR(30) NOT NULL, 
	escalated_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_collection_followups PRIMARY KEY (id), 
	CONSTRAINT fk_collection_followups_customer_id FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT fk_collection_followups_invoice_id FOREIGN KEY(invoice_id) REFERENCES sales_invoices (id), 
	CONSTRAINT fk_collection_followups_owner_id FOREIGN KEY(owner_id) REFERENCES users (id), 
	CONSTRAINT fk_collection_followups_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_collection_followups_customer_id ON collection_followups (customer_id);

CREATE INDEX ix_collection_followups_invoice_id ON collection_followups (invoice_id);

CREATE INDEX ix_collection_followups_company_id ON collection_followups (company_id);

CREATE INDEX ix_collection_followups_status ON collection_followups (status);

CREATE INDEX ix_collection_followups_owner_id ON collection_followups (owner_id);

CREATE TABLE dispatch_records (
	no VARCHAR(40) NOT NULL, 
	order_id INTEGER NOT NULL, 
	pack_id INTEGER NOT NULL, 
	invoice_id INTEGER, 
	warehouse_id INTEGER NOT NULL, 
	transporter VARCHAR(120), 
	vehicle_no VARCHAR(30), 
	driver VARCHAR(120), 
	tracking_no VARCHAR(80), 
	status VARCHAR(30) NOT NULL, 
	dispatched_at TIMESTAMP WITH TIME ZONE, 
	delivered_at TIMESTAMP WITH TIME ZONE, 
	received_by VARCHAR(120), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_dispatch_records PRIMARY KEY (id), 
	CONSTRAINT fk_dispatch_records_order_id FOREIGN KEY(order_id) REFERENCES sales_orders (id), 
	CONSTRAINT fk_dispatch_records_pack_id FOREIGN KEY(pack_id) REFERENCES packing_records (id), 
	CONSTRAINT fk_dispatch_records_invoice_id FOREIGN KEY(invoice_id) REFERENCES sales_invoices (id), 
	CONSTRAINT fk_dispatch_records_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_dispatch_records_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_dispatch_records_status ON dispatch_records (status);

CREATE INDEX ix_dispatch_records_warehouse_id ON dispatch_records (warehouse_id);

CREATE UNIQUE INDEX ix_dispatch_records_pack_id ON dispatch_records (pack_id);

CREATE INDEX ix_dispatch_records_order_id ON dispatch_records (order_id);

CREATE INDEX ix_dispatch_records_company_id ON dispatch_records (company_id);

CREATE INDEX ix_dispatch_records_invoice_id ON dispatch_records (invoice_id);

CREATE TABLE supplier_quotation_items (
	quotation_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	min_order NUMERIC(16, 3) NOT NULL, 
	id SERIAL NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	unit_price NUMERIC(16, 2) NOT NULL, 
	discount_pct NUMERIC(5, 2) NOT NULL, 
	tax_rate NUMERIC(5, 2) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	tax_amount NUMERIC(16, 2) NOT NULL, 
	CONSTRAINT pk_supplier_quotation_items PRIMARY KEY (id), 
	CONSTRAINT fk_supplier_quotation_items_quotation_id FOREIGN KEY(quotation_id) REFERENCES supplier_quotations (id), 
	CONSTRAINT fk_supplier_quotation_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_supplier_quotation_items_product_id ON supplier_quotation_items (product_id);

CREATE INDEX ix_supplier_quotation_items_quotation_id ON supplier_quotation_items (quotation_id);

CREATE TABLE quotation_comparisons (
	rfq_id INTEGER NOT NULL, 
	quotation_id INTEGER NOT NULL, 
	weights JSONB NOT NULL, 
	result JSONB NOT NULL, 
	reason VARCHAR(500) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_quotation_comparisons PRIMARY KEY (id), 
	CONSTRAINT fk_quotation_comparisons_rfq_id FOREIGN KEY(rfq_id) REFERENCES rfqs (id), 
	CONSTRAINT fk_quotation_comparisons_quotation_id FOREIGN KEY(quotation_id) REFERENCES supplier_quotations (id), 
	CONSTRAINT fk_quotation_comparisons_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_quotation_comparisons_company_id ON quotation_comparisons (company_id);

CREATE INDEX ix_quotation_comparisons_rfq_id ON quotation_comparisons (rfq_id);

CREATE INDEX ix_quotation_comparisons_quotation_id ON quotation_comparisons (quotation_id);

CREATE TABLE purchase_orders (
	no VARCHAR(40) NOT NULL, 
	revision INTEGER NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	requisition_id INTEGER, 
	rfq_id INTEGER, 
	quotation_id INTEGER, 
	warehouse_id INTEGER NOT NULL, 
	buyer_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	order_on DATE NOT NULL, 
	expected_on DATE, 
	payment_days INTEGER NOT NULL, 
	terms TEXT, 
	freight NUMERIC(16, 2) NOT NULL, 
	other_charges NUMERIC(16, 2) NOT NULL, 
	subtotal NUMERIC(16, 2) NOT NULL, 
	tax NUMERIC(16, 2) NOT NULL, 
	total NUMERIC(16, 2) NOT NULL, 
	sent_at TIMESTAMP WITH TIME ZONE, 
	confirmed_at TIMESTAMP WITH TIME ZONE, 
	promised_on DATE, 
	supplier_note VARCHAR(500), 
	cancel_reason VARCHAR(300), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_purchase_orders PRIMARY KEY (id), 
	CONSTRAINT uq_purchase_orders_company_id_no UNIQUE (company_id, no), 
	CONSTRAINT fk_purchase_orders_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_purchase_orders_requisition_id FOREIGN KEY(requisition_id) REFERENCES purchase_requisitions (id), 
	CONSTRAINT fk_purchase_orders_rfq_id FOREIGN KEY(rfq_id) REFERENCES rfqs (id), 
	CONSTRAINT fk_purchase_orders_quotation_id FOREIGN KEY(quotation_id) REFERENCES supplier_quotations (id), 
	CONSTRAINT fk_purchase_orders_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_purchase_orders_buyer_id FOREIGN KEY(buyer_id) REFERENCES users (id), 
	CONSTRAINT fk_purchase_orders_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_purchase_orders_requisition_id ON purchase_orders (requisition_id);

CREATE INDEX ix_purchase_orders_buyer_id ON purchase_orders (buyer_id);

CREATE INDEX ix_purchase_orders_rfq_id ON purchase_orders (rfq_id);

CREATE INDEX ix_purchase_orders_quotation_id ON purchase_orders (quotation_id);

CREATE INDEX ix_purchase_orders_status ON purchase_orders (status);

CREATE INDEX ix_purchase_orders_company_id ON purchase_orders (company_id);

CREATE INDEX ix_purchase_orders_supplier_id ON purchase_orders (supplier_id);

CREATE INDEX ix_purchase_orders_warehouse_id ON purchase_orders (warehouse_id);

CREATE TABLE receipt_allocations (
	receipt_id INTEGER NOT NULL, 
	invoice_id INTEGER NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_receipt_allocations PRIMARY KEY (id), 
	CONSTRAINT fk_receipt_allocations_receipt_id FOREIGN KEY(receipt_id) REFERENCES receipts (id), 
	CONSTRAINT fk_receipt_allocations_invoice_id FOREIGN KEY(invoice_id) REFERENCES sales_invoices (id)
);

CREATE INDEX ix_receipt_allocations_receipt_id ON receipt_allocations (receipt_id);

CREATE INDEX ix_receipt_allocations_invoice_id ON receipt_allocations (invoice_id);

CREATE TABLE sales_return_items (
	return_id INTEGER NOT NULL, 
	invoice_item_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	good_qty NUMERIC(16, 3) NOT NULL, 
	damaged_qty NUMERIC(16, 3) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_sales_return_items PRIMARY KEY (id), 
	CONSTRAINT fk_sales_return_items_return_id FOREIGN KEY(return_id) REFERENCES sales_returns (id), 
	CONSTRAINT fk_sales_return_items_invoice_item_id FOREIGN KEY(invoice_item_id) REFERENCES sales_invoice_items (id), 
	CONSTRAINT fk_sales_return_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_sales_return_items_invoice_item_id ON sales_return_items (invoice_item_id);

CREATE INDEX ix_sales_return_items_product_id ON sales_return_items (product_id);

CREATE INDEX ix_sales_return_items_return_id ON sales_return_items (return_id);

CREATE TABLE dispatch_items (
	dispatch_id INTEGER NOT NULL, 
	order_item_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	cost NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_dispatch_items PRIMARY KEY (id), 
	CONSTRAINT fk_dispatch_items_dispatch_id FOREIGN KEY(dispatch_id) REFERENCES dispatch_records (id), 
	CONSTRAINT fk_dispatch_items_order_item_id FOREIGN KEY(order_item_id) REFERENCES sales_order_items (id), 
	CONSTRAINT fk_dispatch_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_dispatch_items_order_item_id ON dispatch_items (order_item_id);

CREATE INDEX ix_dispatch_items_dispatch_id ON dispatch_items (dispatch_id);

CREATE INDEX ix_dispatch_items_product_id ON dispatch_items (product_id);

CREATE TABLE purchase_order_items (
	po_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	requisition_item_id INTEGER, 
	received NUMERIC(16, 3) NOT NULL, 
	rejected NUMERIC(16, 3) NOT NULL, 
	invoiced NUMERIC(16, 3) NOT NULL, 
	id SERIAL NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	unit_price NUMERIC(16, 2) NOT NULL, 
	discount_pct NUMERIC(5, 2) NOT NULL, 
	tax_rate NUMERIC(5, 2) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	tax_amount NUMERIC(16, 2) NOT NULL, 
	CONSTRAINT pk_purchase_order_items PRIMARY KEY (id), 
	CONSTRAINT ck_purchase_order_items_positive CHECK (received >= 0 and invoiced >= 0), 
	CONSTRAINT fk_purchase_order_items_po_id FOREIGN KEY(po_id) REFERENCES purchase_orders (id), 
	CONSTRAINT fk_purchase_order_items_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_purchase_order_items_requisition_item_id FOREIGN KEY(requisition_item_id) REFERENCES purchase_requisition_items (id)
);

CREATE INDEX ix_purchase_order_items_po_id ON purchase_order_items (po_id);

CREATE INDEX ix_purchase_order_items_product_id ON purchase_order_items (product_id);

CREATE INDEX ix_purchase_order_items_requisition_item_id ON purchase_order_items (requisition_item_id);

CREATE TABLE purchase_order_revisions (
	po_id INTEGER NOT NULL, 
	revision INTEGER NOT NULL, 
	reason VARCHAR(300) NOT NULL, 
	snapshot JSONB NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_purchase_order_revisions PRIMARY KEY (id), 
	CONSTRAINT fk_purchase_order_revisions_po_id FOREIGN KEY(po_id) REFERENCES purchase_orders (id), 
	CONSTRAINT fk_purchase_order_revisions_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_purchase_order_revisions_company_id ON purchase_order_revisions (company_id);

CREATE INDEX ix_purchase_order_revisions_po_id ON purchase_order_revisions (po_id);

CREATE TABLE purchase_deliveries (
	no VARCHAR(40) NOT NULL, 
	po_id INTEGER NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	shipped_on DATE, 
	expected_on DATE, 
	transporter VARCHAR(120), 
	vehicle_no VARCHAR(30), 
	tracking_no VARCHAR(80), 
	notes VARCHAR(300), 
	lines JSONB NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_purchase_deliveries PRIMARY KEY (id), 
	CONSTRAINT fk_purchase_deliveries_po_id FOREIGN KEY(po_id) REFERENCES purchase_orders (id), 
	CONSTRAINT fk_purchase_deliveries_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_purchase_deliveries_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_purchase_deliveries_company_id ON purchase_deliveries (company_id);

CREATE INDEX ix_purchase_deliveries_supplier_id ON purchase_deliveries (supplier_id);

CREATE INDEX ix_purchase_deliveries_po_id ON purchase_deliveries (po_id);

CREATE INDEX ix_purchase_deliveries_status ON purchase_deliveries (status);

CREATE TABLE supplier_invoices (
	no VARCHAR(40) NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	po_id INTEGER NOT NULL, 
	invoice_no VARCHAR(60) NOT NULL, 
	invoice_key VARCHAR(60) NOT NULL, 
	invoice_on DATE NOT NULL, 
	due_on DATE, 
	status VARCHAR(30) NOT NULL, 
	subtotal NUMERIC(16, 2) NOT NULL, 
	tax NUMERIC(16, 2) NOT NULL, 
	charges NUMERIC(16, 2) NOT NULL, 
	total NUMERIC(16, 2) NOT NULL, 
	paid NUMERIC(16, 2) NOT NULL, 
	debited NUMERIC(16, 2) NOT NULL, 
	decided_by INTEGER, 
	resolve_reason VARCHAR(300), 
	posted_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_supplier_invoices PRIMARY KEY (id), 
	CONSTRAINT uq_supplier_invoices_company_id_supplier_id_invoice_key UNIQUE (company_id, supplier_id, invoice_key), 
	CONSTRAINT fk_supplier_invoices_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_supplier_invoices_po_id FOREIGN KEY(po_id) REFERENCES purchase_orders (id), 
	CONSTRAINT fk_supplier_invoices_decided_by FOREIGN KEY(decided_by) REFERENCES users (id), 
	CONSTRAINT fk_supplier_invoices_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_supplier_invoices_company_id ON supplier_invoices (company_id);

CREATE INDEX ix_supplier_invoices_decided_by ON supplier_invoices (decided_by);

CREATE INDEX ix_supplier_invoices_po_id ON supplier_invoices (po_id);

CREATE INDEX ix_supplier_invoices_supplier_id ON supplier_invoices (supplier_id);

CREATE INDEX ix_supplier_invoices_status ON supplier_invoices (status);

CREATE TABLE goods_receipts (
	no VARCHAR(40) NOT NULL, 
	po_id INTEGER NOT NULL, 
	delivery_id INTEGER, 
	supplier_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	received_on DATE NOT NULL, 
	challan_no VARCHAR(60), 
	vehicle_no VARCHAR(30), 
	notes VARCHAR(500), 
	inspected_by INTEGER, 
	approved_by INTEGER, 
	posted_by INTEGER, 
	posted_at TIMESTAMP WITH TIME ZONE, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_goods_receipts PRIMARY KEY (id), 
	CONSTRAINT uq_goods_receipts_company_id_no UNIQUE (company_id, no), 
	CONSTRAINT fk_goods_receipts_po_id FOREIGN KEY(po_id) REFERENCES purchase_orders (id), 
	CONSTRAINT fk_goods_receipts_delivery_id FOREIGN KEY(delivery_id) REFERENCES purchase_deliveries (id), 
	CONSTRAINT fk_goods_receipts_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_goods_receipts_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_goods_receipts_inspected_by FOREIGN KEY(inspected_by) REFERENCES users (id), 
	CONSTRAINT fk_goods_receipts_approved_by FOREIGN KEY(approved_by) REFERENCES users (id), 
	CONSTRAINT fk_goods_receipts_posted_by FOREIGN KEY(posted_by) REFERENCES users (id), 
	CONSTRAINT fk_goods_receipts_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_goods_receipts_delivery_id ON goods_receipts (delivery_id);

CREATE INDEX ix_goods_receipts_posted_by ON goods_receipts (posted_by);

CREATE INDEX ix_goods_receipts_supplier_id ON goods_receipts (supplier_id);

CREATE INDEX ix_goods_receipts_inspected_by ON goods_receipts (inspected_by);

CREATE INDEX ix_goods_receipts_warehouse_id ON goods_receipts (warehouse_id);

CREATE INDEX ix_goods_receipts_approved_by ON goods_receipts (approved_by);

CREATE INDEX ix_goods_receipts_company_id ON goods_receipts (company_id);

CREATE INDEX ix_goods_receipts_po_id ON goods_receipts (po_id);

CREATE INDEX ix_goods_receipts_status ON goods_receipts (status);

CREATE TABLE supplier_invoice_items (
	invoice_id INTEGER NOT NULL, 
	po_item_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	unit_price NUMERIC(16, 2) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	tax_amount NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_supplier_invoice_items PRIMARY KEY (id), 
	CONSTRAINT fk_supplier_invoice_items_invoice_id FOREIGN KEY(invoice_id) REFERENCES supplier_invoices (id), 
	CONSTRAINT fk_supplier_invoice_items_po_item_id FOREIGN KEY(po_item_id) REFERENCES purchase_order_items (id), 
	CONSTRAINT fk_supplier_invoice_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_supplier_invoice_items_po_item_id ON supplier_invoice_items (po_item_id);

CREATE INDEX ix_supplier_invoice_items_product_id ON supplier_invoice_items (product_id);

CREATE INDEX ix_supplier_invoice_items_invoice_id ON supplier_invoice_items (invoice_id);

CREATE TABLE purchase_invoice_matches (
	invoice_id INTEGER NOT NULL, 
	product_id INTEGER, 
	"check" VARCHAR(20) NOT NULL, 
	expected NUMERIC(16, 2) NOT NULL, 
	actual NUMERIC(16, 2) NOT NULL, 
	ok BOOLEAN NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_purchase_invoice_matches PRIMARY KEY (id), 
	CONSTRAINT fk_purchase_invoice_matches_invoice_id FOREIGN KEY(invoice_id) REFERENCES supplier_invoices (id), 
	CONSTRAINT fk_purchase_invoice_matches_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_purchase_invoice_matches_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_purchase_invoice_matches_product_id ON purchase_invoice_matches (product_id);

CREATE INDEX ix_purchase_invoice_matches_company_id ON purchase_invoice_matches (company_id);

CREATE INDEX ix_purchase_invoice_matches_invoice_id ON purchase_invoice_matches (invoice_id);

CREATE TABLE supplier_payments (
	no VARCHAR(40) NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	invoice_id INTEGER NOT NULL, 
	paid_on DATE NOT NULL, 
	method VARCHAR(20) NOT NULL, 
	reference VARCHAR(80), 
	amount NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_supplier_payments PRIMARY KEY (id), 
	CONSTRAINT fk_supplier_payments_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_supplier_payments_invoice_id FOREIGN KEY(invoice_id) REFERENCES supplier_invoices (id), 
	CONSTRAINT fk_supplier_payments_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_supplier_payments_supplier_id ON supplier_payments (supplier_id);

CREATE INDEX ix_supplier_payments_invoice_id ON supplier_payments (invoice_id);

CREATE INDEX ix_supplier_payments_company_id ON supplier_payments (company_id);

CREATE TABLE stock_serial_numbers (
	product_id INTEGER NOT NULL, 
	serial_no VARCHAR(80) NOT NULL, 
	warehouse_id INTEGER, 
	status VARCHAR(30) NOT NULL, 
	grn_id INTEGER, 
	dispatch_id INTEGER, 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_stock_serial_numbers PRIMARY KEY (id), 
	CONSTRAINT uq_stock_serial_numbers_company_id_product_id_serial_no UNIQUE (company_id, product_id, serial_no), 
	CONSTRAINT fk_stock_serial_numbers_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_stock_serial_numbers_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_stock_serial_numbers_grn_id FOREIGN KEY(grn_id) REFERENCES goods_receipts (id), 
	CONSTRAINT fk_stock_serial_numbers_dispatch_id FOREIGN KEY(dispatch_id) REFERENCES dispatch_records (id), 
	CONSTRAINT fk_stock_serial_numbers_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_stock_serial_numbers_warehouse_id ON stock_serial_numbers (warehouse_id);

CREATE INDEX ix_stock_serial_numbers_dispatch_id ON stock_serial_numbers (dispatch_id);

CREATE INDEX ix_stock_serial_numbers_product_id ON stock_serial_numbers (product_id);

CREATE INDEX ix_stock_serial_numbers_grn_id ON stock_serial_numbers (grn_id);

CREATE INDEX ix_stock_serial_numbers_company_id ON stock_serial_numbers (company_id);

CREATE INDEX ix_stock_serial_numbers_status ON stock_serial_numbers (status);

CREATE TABLE goods_receipt_items (
	grn_id INTEGER NOT NULL, 
	po_item_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	ordered NUMERIC(16, 3) NOT NULL, 
	received NUMERIC(16, 3) NOT NULL, 
	accepted NUMERIC(16, 3) NOT NULL, 
	rejected NUMERIC(16, 3) NOT NULL, 
	damaged NUMERIC(16, 3) NOT NULL, 
	returned NUMERIC(16, 3) NOT NULL, 
	unit_cost NUMERIC(16, 4) NOT NULL, 
	location_id INTEGER, 
	batch_no VARCHAR(60), 
	made_on DATE, 
	expires_on DATE, 
	serials JSONB NOT NULL, 
	remarks VARCHAR(300), 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_goods_receipt_items PRIMARY KEY (id), 
	CONSTRAINT ck_goods_receipt_items_split CHECK (accepted + rejected + damaged <= received), 
	CONSTRAINT fk_goods_receipt_items_grn_id FOREIGN KEY(grn_id) REFERENCES goods_receipts (id), 
	CONSTRAINT fk_goods_receipt_items_po_item_id FOREIGN KEY(po_item_id) REFERENCES purchase_order_items (id), 
	CONSTRAINT fk_goods_receipt_items_product_id FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT fk_goods_receipt_items_location_id FOREIGN KEY(location_id) REFERENCES warehouse_locations (id)
);

CREATE INDEX ix_goods_receipt_items_po_item_id ON goods_receipt_items (po_item_id);

CREATE INDEX ix_goods_receipt_items_location_id ON goods_receipt_items (location_id);

CREATE INDEX ix_goods_receipt_items_product_id ON goods_receipt_items (product_id);

CREATE INDEX ix_goods_receipt_items_grn_id ON goods_receipt_items (grn_id);

CREATE TABLE purchase_returns (
	no VARCHAR(40) NOT NULL, 
	grn_id INTEGER NOT NULL, 
	po_id INTEGER NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	warehouse_id INTEGER NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	reason VARCHAR(300) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	dispatched_at TIMESTAMP WITH TIME ZONE, 
	acknowledged_at TIMESTAMP WITH TIME ZONE, 
	debit_note_no VARCHAR(40), 
	id SERIAL NOT NULL, 
	company_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by INTEGER, 
	updated_by INTEGER, 
	CONSTRAINT pk_purchase_returns PRIMARY KEY (id), 
	CONSTRAINT fk_purchase_returns_grn_id FOREIGN KEY(grn_id) REFERENCES goods_receipts (id), 
	CONSTRAINT fk_purchase_returns_po_id FOREIGN KEY(po_id) REFERENCES purchase_orders (id), 
	CONSTRAINT fk_purchase_returns_supplier_id FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_purchase_returns_warehouse_id FOREIGN KEY(warehouse_id) REFERENCES warehouses (id), 
	CONSTRAINT fk_purchase_returns_company_id FOREIGN KEY(company_id) REFERENCES companies (id)
);

CREATE INDEX ix_purchase_returns_supplier_id ON purchase_returns (supplier_id);

CREATE INDEX ix_purchase_returns_status ON purchase_returns (status);

CREATE INDEX ix_purchase_returns_company_id ON purchase_returns (company_id);

CREATE INDEX ix_purchase_returns_grn_id ON purchase_returns (grn_id);

CREATE INDEX ix_purchase_returns_warehouse_id ON purchase_returns (warehouse_id);

CREATE INDEX ix_purchase_returns_po_id ON purchase_returns (po_id);

CREATE TABLE purchase_return_items (
	return_id INTEGER NOT NULL, 
	grn_item_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	bucket VARCHAR(12) NOT NULL, 
	qty NUMERIC(16, 3) NOT NULL, 
	amount NUMERIC(16, 2) NOT NULL, 
	tax_amount NUMERIC(16, 2) NOT NULL, 
	id SERIAL NOT NULL, 
	CONSTRAINT pk_purchase_return_items PRIMARY KEY (id), 
	CONSTRAINT fk_purchase_return_items_return_id FOREIGN KEY(return_id) REFERENCES purchase_returns (id), 
	CONSTRAINT fk_purchase_return_items_grn_item_id FOREIGN KEY(grn_item_id) REFERENCES goods_receipt_items (id), 
	CONSTRAINT fk_purchase_return_items_product_id FOREIGN KEY(product_id) REFERENCES products (id)
);

CREATE INDEX ix_purchase_return_items_return_id ON purchase_return_items (return_id);

CREATE INDEX ix_purchase_return_items_grn_item_id ON purchase_return_items (grn_item_id);

CREATE INDEX ix_purchase_return_items_product_id ON purchase_return_items (product_id);

ALTER TABLE sales_targets ADD CONSTRAINT fk_sales_targets_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE stock_serial_numbers ADD CONSTRAINT fk_stock_serial_numbers_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE suppliers ADD CONSTRAINT fk_suppliers_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE leads ADD CONSTRAINT fk_leads_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE pipeline_stages ADD CONSTRAINT fk_pipeline_stages_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE dispatch_records ADD CONSTRAINT fk_dispatch_records_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE teams ADD CONSTRAINT fk_teams_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE supplier_evaluations ADD CONSTRAINT fk_supplier_evaluations_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE attachments ADD CONSTRAINT fk_attachments_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE approval_delegations ADD CONSTRAINT fk_approval_delegations_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE supplier_products ADD CONSTRAINT fk_supplier_products_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE price_lists ADD CONSTRAINT fk_price_lists_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE approval_rules ADD CONSTRAINT fk_approval_rules_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE sales_invoices ADD CONSTRAINT fk_sales_invoices_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE product_categories ADD CONSTRAINT fk_product_categories_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE purchase_orders ADD CONSTRAINT fk_purchase_orders_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE reorder_rules ADD CONSTRAINT fk_reorder_rules_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE stock_serial_numbers ADD CONSTRAINT fk_stock_serial_numbers_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE departments ADD CONSTRAINT fk_departments_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE customers ADD CONSTRAINT fk_customers_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE incentive_rules ADD CONSTRAINT fk_incentive_rules_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE stock_audits ADD CONSTRAINT fk_stock_audits_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE packing_records ADD CONSTRAINT fk_packing_records_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE supplier_change_requests ADD CONSTRAINT fk_supplier_change_requests_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE field_visits ADD CONSTRAINT fk_field_visits_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE teams ADD CONSTRAINT fk_teams_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE sales_orders ADD CONSTRAINT fk_sales_orders_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE stock_balances ADD CONSTRAINT fk_stock_balances_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE departments ADD CONSTRAINT fk_departments_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE price_lists ADD CONSTRAINT fk_price_lists_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE opportunities ADD CONSTRAINT fk_opportunities_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE sales_returns ADD CONSTRAINT fk_sales_returns_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE stock_batches ADD CONSTRAINT fk_stock_batches_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE picking_tasks ADD CONSTRAINT fk_picking_tasks_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE journal_entries ADD CONSTRAINT fk_journal_entries_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE activities ADD CONSTRAINT fk_activities_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE purchase_invoice_matches ADD CONSTRAINT fk_purchase_invoice_matches_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE purchase_order_revisions ADD CONSTRAINT fk_purchase_order_revisions_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE companies ADD CONSTRAINT fk_companies_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE receipts ADD CONSTRAINT fk_receipts_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE companies ADD CONSTRAINT fk_companies_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE approval_rules ADD CONSTRAINT fk_approval_rules_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE stock_transfers ADD CONSTRAINT fk_stock_transfers_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE products ADD CONSTRAINT fk_products_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE supplier_evaluations ADD CONSTRAINT fk_supplier_evaluations_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE warehouses ADD CONSTRAINT fk_warehouses_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE quotations ADD CONSTRAINT fk_quotations_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE incentive_runs ADD CONSTRAINT fk_incentive_runs_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE supplier_quotations ADD CONSTRAINT fk_supplier_quotations_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE dispatch_records ADD CONSTRAINT fk_dispatch_records_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE attachments ADD CONSTRAINT fk_attachments_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE collection_followups ADD CONSTRAINT fk_collection_followups_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE stock_adjustments ADD CONSTRAINT fk_stock_adjustments_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE rfqs ADD CONSTRAINT fk_rfqs_selected_quote_id FOREIGN KEY(selected_quote_id) REFERENCES supplier_quotations (id);

ALTER TABLE sales_targets ADD CONSTRAINT fk_sales_targets_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE leads ADD CONSTRAINT fk_leads_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE field_visits ADD CONSTRAINT fk_field_visits_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE purchase_orders ADD CONSTRAINT fk_purchase_orders_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE roles ADD CONSTRAINT fk_roles_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE roles ADD CONSTRAINT fk_roles_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE supplier_change_requests ADD CONSTRAINT fk_supplier_change_requests_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE rfqs ADD CONSTRAINT fk_rfqs_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE products ADD CONSTRAINT fk_products_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE warehouse_tasks ADD CONSTRAINT fk_warehouse_tasks_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE purchase_deliveries ADD CONSTRAINT fk_purchase_deliveries_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE purchase_returns ADD CONSTRAINT fk_purchase_returns_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE quotations ADD CONSTRAINT fk_quotations_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE approval_requests ADD CONSTRAINT fk_approval_requests_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE stock_audits ADD CONSTRAINT fk_stock_audits_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE purchase_order_revisions ADD CONSTRAINT fk_purchase_order_revisions_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE reorder_rules ADD CONSTRAINT fk_reorder_rules_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE lead_assignments ADD CONSTRAINT fk_lead_assignments_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE goods_receipts ADD CONSTRAINT fk_goods_receipts_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE suppliers ADD CONSTRAINT fk_suppliers_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE supplier_messages ADD CONSTRAINT fk_supplier_messages_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE quotation_comparisons ADD CONSTRAINT fk_quotation_comparisons_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE customers ADD CONSTRAINT fk_customers_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE supplier_invoices ADD CONSTRAINT fk_supplier_invoices_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE supplier_payments ADD CONSTRAINT fk_supplier_payments_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE employee_profiles ADD CONSTRAINT fk_employee_profiles_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE supplier_payments ADD CONSTRAINT fk_supplier_payments_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE stock_lots ADD CONSTRAINT fk_stock_lots_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE goods_receipts ADD CONSTRAINT fk_goods_receipts_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE branches ADD CONSTRAINT fk_branches_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE packing_records ADD CONSTRAINT fk_packing_records_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE picking_tasks ADD CONSTRAINT fk_picking_tasks_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE purchase_requisitions ADD CONSTRAINT fk_purchase_requisitions_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE users ADD CONSTRAINT fk_users_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE stock_reservations ADD CONSTRAINT fk_stock_reservations_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE opportunities ADD CONSTRAINT fk_opportunities_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE rfqs ADD CONSTRAINT fk_rfqs_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE users ADD CONSTRAINT fk_users_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE employee_profiles ADD CONSTRAINT fk_employee_profiles_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE stock_lots ADD CONSTRAINT fk_stock_lots_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE lead_assignments ADD CONSTRAINT fk_lead_assignments_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE sales_returns ADD CONSTRAINT fk_sales_returns_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE supplier_quotations ADD CONSTRAINT fk_supplier_quotations_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE stock_reservations ADD CONSTRAINT fk_stock_reservations_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE stock_balances ADD CONSTRAINT fk_stock_balances_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE approval_requests ADD CONSTRAINT fk_approval_requests_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE warehouses ADD CONSTRAINT fk_warehouses_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE lead_sources ADD CONSTRAINT fk_lead_sources_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE approval_delegations ADD CONSTRAINT fk_approval_delegations_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE branches ADD CONSTRAINT fk_branches_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE stock_adjustments ADD CONSTRAINT fk_stock_adjustments_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE quotation_comparisons ADD CONSTRAINT fk_quotation_comparisons_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE supplier_products ADD CONSTRAINT fk_supplier_products_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE pipeline_stages ADD CONSTRAINT fk_pipeline_stages_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE collection_followups ADD CONSTRAINT fk_collection_followups_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE supplier_invoices ADD CONSTRAINT fk_supplier_invoices_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE incentive_runs ADD CONSTRAINT fk_incentive_runs_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE product_units ADD CONSTRAINT fk_product_units_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE incentive_rules ADD CONSTRAINT fk_incentive_rules_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE warehouse_tasks ADD CONSTRAINT fk_warehouse_tasks_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE supplier_messages ADD CONSTRAINT fk_supplier_messages_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE product_units ADD CONSTRAINT fk_product_units_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE stock_transfers ADD CONSTRAINT fk_stock_transfers_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE purchase_requisitions ADD CONSTRAINT fk_purchase_requisitions_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE journal_entries ADD CONSTRAINT fk_journal_entries_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE product_categories ADD CONSTRAINT fk_product_categories_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE activities ADD CONSTRAINT fk_activities_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE purchase_invoice_matches ADD CONSTRAINT fk_purchase_invoice_matches_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE receipts ADD CONSTRAINT fk_receipts_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE sales_invoices ADD CONSTRAINT fk_sales_invoices_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE purchase_returns ADD CONSTRAINT fk_purchase_returns_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE warehouse_locations ADD CONSTRAINT fk_warehouse_locations_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE purchase_deliveries ADD CONSTRAINT fk_purchase_deliveries_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE warehouse_locations ADD CONSTRAINT fk_warehouse_locations_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE stock_batches ADD CONSTRAINT fk_stock_batches_created_by FOREIGN KEY(created_by) REFERENCES users (id);

ALTER TABLE lead_sources ADD CONSTRAINT fk_lead_sources_updated_by FOREIGN KEY(updated_by) REFERENCES users (id);

ALTER TABLE sales_orders ADD CONSTRAINT fk_sales_orders_created_by FOREIGN KEY(created_by) REFERENCES users (id);
