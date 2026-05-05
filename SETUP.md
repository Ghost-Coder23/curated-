# Project Setup Guide

This guide will walk you through setting up the Curated Django E-commerce project on your local machine and preparing it for production.

## Prerequisites

- Python 3.10 or higher
- `pip` (Python package installer)
- `venv` (Python virtual environment module)

## Local Installation

1. **Clone the repository** (if not already done):
   ```bash
   git clone <repository-url>
   cd curated_project
   ```

2. **Create a virtual environment**:
   ```bash
   python -m venv venv
   ```

3. **Activate the virtual environment**:
   - On Windows: `venv\Scripts\activate`
   - On macOS/Linux: `source venv/bin/activate`

4. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

5. **Set up Environment Variables**:
   Create a `.env` file in the root directory (copy from `.env.example` if available) and fill in your Paynow credentials:
   ```env
   PAYNOW_INTEGRATION_ID=your_id
   PAYNOW_INTEGRATION_KEY=your_key
   PAYNOW_RETURN_URL=http://localhost:8000/paynow/return/
   PAYNOW_RESULT_URL=http://localhost:8000/paynow/result/
   ```

6. **Run Migrations**:
   ```bash
   python manage.py migrate
   ```

7. **Seed the Database** (Optional but recommended for testing):
   ```bash
   python manage.py seed_products
   ```

8. **Create a Superuser** (for Admin access):
   ```bash
   python manage.py createsuperuser
   ```

9. **Run the Development Server**:
   ```bash
   python manage.py runserver
   ```
   Access the site at `http://127.0.0.1:8000/` and the admin panel at `http://127.0.0.1:8000/admin/`.

## Production Deployment

1. **Update Settings**:
   In `curated_project/settings.py`:
   - Set `DEBUG = False`.
   - Update `ALLOWED_HOSTS` with your production domains (e.g., `['curated.co.zw', 'www.curated.co.zw']`).
   - Use a strong, unique `SECRET_KEY`.

2. **Static Files**:
   Collect static files for production:
   ```bash
   python manage.py collectstatic
   ```

3. **Database**:
   For production, consider switching from SQLite to a more robust database like PostgreSQL or MySQL.

4. **Web Server**:
   Use a production-grade web server like Gunicorn or uWSGI behind a reverse proxy like Nginx.
