# Project Guide - Curated Django E-commerce

Welcome to the Curated project. This guide explains the project's architecture, key features, and how to maintain the codebase.

## Codebase Structure

- **`curated_project/`**: Project configuration.
  - `settings.py`: Main configuration file including database, apps, and static/media settings.
  - `urls.py`: Main URL routing that includes app-specific URLs.
- **`store/`**: The core application logic.
  - `models.py`: Database schema for Products, Categories, Orders, Wishlists, Addresses, and Support Chats.
  - `views.py`: Logic for rendering templates and handling API requests.
  - `forms.py`: Django forms for contact, addresses, and support.
  - `admin.py` & `admin_site.py`: Customizations for the professional Django Admin dashboard.
  - `signals.py`: Automated tasks like order tracking number generation.
  - `context_processors.py`: Global variables available in all templates (e.g., cart count).
- **`templates/`**: HTML files using Django Template Language.
  - `base.html`: Global layout with navbar and footer.
  - `store/`: Page-specific templates.
- **`static/`**: Front-end assets.
  - `css/main.css`: The primary design system.
  - `css/admin_theme.css`: Custom professional theme for the admin panel.
  - `js/main.js`: Client-side logic for the cart and UI interactions.

## Key Features

### 1. Professional Admin Dashboard
The Django admin has been heavily customized to serve as a high-end "Command Center." It features a custom dashboard with live store metrics (Revenue, Orders, etc.) and a dark-themed, high-contrast design.

### 2. Dynamic Product System
- **Images**: Supports both local image uploads and external image URLs.
- **Ratings**: Automatically calculates average ratings and review counts from real customer feedback.
- **Deals**: Easily mark products as "Deals" to display sale badges and original prices.

### 3. Integrated Payment System
Uses Paynow for local Zimbabwean mobile money payments (Ecocash, OneMoney, etc.). The checkout flow generates a tracking number and initiates a payment prompt to the customer's phone.

### 4. Customer Support System
Logged-in users can start support threads directly from their account. Admins can view and respond to these threads in the admin panel, creating a seamless support experience.

### 5. Mobile-First Design
Both the customer storefront and the admin dashboard are fully responsive, optimized for use on desktops, tablets, and mobile phones.

## Maintenance Tips

- **Adding New Products**: Use the Admin Panel to either upload an image or provide a URL.
- **Updating Styles**: Main styles are in `static/css/main.css`. Admin-specific styles are in `static/css/admin_theme.css`.
- **Managing Orders**: Orders appear in the Admin Panel. You can update their status to notify customers automatically.
