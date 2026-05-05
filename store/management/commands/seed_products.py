from django.core.management.base import BaseCommand
from store.models import Category, Product, Review
from django.contrib.auth.models import User

PRODUCTS = [
    {"name": "Organic Avocados (6 pack)", "price": 5.99, "original_price": 7.99, "category": "groceries", "rating": 4.5, "reviews": 128, "image": "https://images.unsplash.com/photo-1523049673857-eb18f1d7b578?w=400&h=400&fit=crop", "description": "Fresh organic avocados, perfectly ripe and ready to eat. Sourced from sustainable farms.", "is_deal": True},
    {"name": "Extra Virgin Olive Oil 500ml", "price": 12.99, "category": "groceries", "rating": 4.8, "reviews": 256, "image": "https://images.unsplash.com/photo-1474979266404-7eaacbcd87c5?w=400&h=400&fit=crop", "description": "Premium cold-pressed extra virgin olive oil from Mediterranean groves."},
    {"name": "Whole Grain Pasta Pack", "price": 3.49, "original_price": 4.99, "category": "groceries", "rating": 4.2, "reviews": 89, "image": "https://images.unsplash.com/photo-1551462147-ff29053bfc14?w=400&h=400&fit=crop", "description": "Nutritious whole grain pasta, perfect for healthy meals.", "is_deal": True},
    {"name": "Fresh Strawberries 1lb", "price": 4.99, "category": "groceries", "rating": 4.6, "reviews": 312, "image": "https://images.unsplash.com/photo-1464965911861-746a04b4bca6?w=400&h=400&fit=crop", "description": "Sweet and juicy strawberries, freshly picked from local farms."},
    {"name": "Organic Honey 16oz", "price": 8.99, "original_price": 11.99, "category": "groceries", "rating": 4.9, "reviews": 445, "image": "https://images.unsplash.com/photo-1587049352846-4a222e784d38?w=400&h=400&fit=crop", "description": "Pure organic wildflower honey, raw and unfiltered.", "is_deal": True},
    {"name": "Mixed Nuts Premium 1lb", "price": 9.99, "category": "groceries", "rating": 4.3, "reviews": 198, "image": "https://images.unsplash.com/photo-1536816579748-4ecb3f03d72a?w=400&h=400&fit=crop", "description": "A premium blend of almonds, cashews, walnuts, and pecans."},
    {"name": "Classic Denim Jacket", "price": 49.99, "original_price": 79.99, "category": "fashion", "rating": 4.4, "reviews": 167, "image": "https://images.unsplash.com/photo-1576995853123-5a10305d93c0?w=400&h=400&fit=crop", "description": "Timeless denim jacket with a modern fit. Perfect for layering.", "is_deal": True},
    {"name": "Linen Summer Dress", "price": 39.99, "category": "fashion", "rating": 4.7, "reviews": 203, "image": "https://images.unsplash.com/photo-1595777457583-95e059d581b8?w=400&h=400&fit=crop", "description": "Elegant linen dress, breathable and stylish for warm days."},
    {"name": "Canvas Sneakers", "price": 34.99, "category": "fashion", "rating": 4.3, "reviews": 178, "image": "https://images.unsplash.com/photo-1525966222134-fcfa99b8ae77?w=400&h=400&fit=crop", "description": "Comfortable canvas sneakers with a classic design."},
    {"name": "Silk Scarf Collection", "price": 24.99, "original_price": 34.99, "category": "fashion", "rating": 4.6, "reviews": 92, "image": "https://images.unsplash.com/photo-1601924921557-45e8e0db4028?w=400&h=400&fit=crop", "description": "Luxurious silk scarves in vibrant patterns and colors.", "is_deal": True},
    {"name": "Cotton T-Shirt 3-Pack", "price": 29.99, "category": "fashion", "rating": 4.5, "reviews": 534, "image": "https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?w=400&h=400&fit=crop", "description": "Essential cotton t-shirts in classic colors. Ultra-soft fabric."},
    {"name": "Ceramic Vase Set", "price": 28.99, "original_price": 39.99, "category": "home", "rating": 4.7, "reviews": 145, "image": "https://images.unsplash.com/photo-1578500494198-246f612d3b3d?w=400&h=400&fit=crop", "description": "Elegant ceramic vases in muted tones. Perfect for modern decor.", "is_deal": True},
    {"name": "Scented Candle Collection", "price": 19.99, "category": "home", "rating": 4.8, "reviews": 389, "image": "https://images.unsplash.com/photo-1602028915047-37269d1a73f7?w=400&h=400&fit=crop", "description": "Hand-poured soy candles with natural essential oils."},
    {"name": "Throw Blanket - Chunky Knit", "price": 44.99, "category": "home", "rating": 4.6, "reviews": 201, "image": "https://images.unsplash.com/photo-1580301762395-21ce6d555b43?w=400&h=400&fit=crop", "description": "Cozy chunky knit throw blanket for your living space."},
    {"name": "Bamboo Cutting Board Set", "price": 22.99, "original_price": 29.99, "category": "home", "rating": 4.4, "reviews": 167, "image": "https://images.unsplash.com/photo-1594226801341-41427b4e5c22?w=400&h=400&fit=crop", "description": "Durable bamboo cutting boards in three sizes. Eco-friendly kitchen essential.", "is_deal": True},
    {"name": "Linen Cushion Covers (2)", "price": 18.99, "category": "home", "rating": 4.5, "reviews": 113, "image": "https://images.unsplash.com/photo-1584100936595-c0654b55a2e2?w=400&h=400&fit=crop", "description": "Premium linen cushion covers in neutral tones."},
    {"name": "Wireless Bluetooth Earbuds", "price": 29.99, "original_price": 49.99, "category": "gadgets", "rating": 4.5, "reviews": 342, "image": "https://images.unsplash.com/photo-1590658268037-6bf12f032f55?w=400&h=400&fit=crop", "description": "True wireless earbuds with noise cancellation and 24-hour battery life.", "is_deal": True},
    {"name": "Portable Power Bank 10000mAh", "price": 19.99, "category": "gadgets", "rating": 4.4, "reviews": 276, "image": "https://images.unsplash.com/photo-1609091839311-d5365f9ff1c5?w=400&h=400&fit=crop", "description": "Slim portable charger with dual USB ports and fast charging support."},
    {"name": "Smart LED Desk Lamp", "price": 34.99, "original_price": 44.99, "category": "gadgets", "rating": 4.6, "reviews": 158, "image": "https://images.unsplash.com/photo-1507473885765-e6ed057ab6fe?w=400&h=400&fit=crop", "description": "Touch-controlled desk lamp with adjustable brightness and color temperature.", "is_deal": True},
    {"name": "Wireless Charging Pad", "price": 14.99, "category": "gadgets", "rating": 4.3, "reviews": 412, "image": "https://images.unsplash.com/photo-1586816879360-004f5b0c51e3?w=400&h=400&fit=crop", "description": "Fast wireless charging pad compatible with all Qi-enabled devices."},
]

REVIEWS = [
    {"user_name": "Sarah M.", "rating": 5, "comment": "Absolutely love this product! Great quality and fast delivery."},
    {"user_name": "James K.", "rating": 4, "comment": "Very good value for the price. Would buy again."},
    {"user_name": "Emily R.", "rating": 5, "comment": "Exceeded my expectations. Highly recommend!"},
    {"user_name": "Michael T.", "rating": 3, "comment": "Decent product, packaging could be better."},
    {"user_name": "Lisa W.", "rating": 4, "comment": "Nice quality, arrived on time. Happy with the purchase."},
]

CATEGORIES = [
    {"name": "Groceries", "slug": "groceries"},
    {"name": "Fashion", "slug": "fashion"},
    {"name": "Home Goods", "slug": "home"},
    {"name": "Gadgets", "slug": "gadgets"},
]


class Command(BaseCommand):
    help = 'Seed the database with initial products and categories'

    def handle(self, *args, **options):
        self.stdout.write('Seeding categories...')
        cats = {}
        for c in CATEGORIES:
            obj, created = Category.objects.get_or_create(slug=c['slug'], defaults={'name': c['name']})
            cats[c['slug']] = obj
            if created:
                self.stdout.write(f'  Created category: {obj.name}')

        self.stdout.write('Seeding products...')
        for p in PRODUCTS:
            cat = cats[p['category']]
            obj, created = Product.objects.get_or_create(
                name=p['name'],
                defaults={
                    'price': p['price'],
                    'original_price': p.get('original_price'),
                    'category': cat,
                    'description': p['description'],
                    'is_deal': p.get('is_deal', False),
                }
            )
            if created:
                # Add sample reviews to first 5 products
                if obj.id <= 5:
                    for r in REVIEWS:
                        Review.objects.get_or_create(
                            product=obj,
                            user_name=r['user_name'],
                            defaults={'rating': r['rating'], 'comment': r['comment']}
                        )
                self.stdout.write(f'  Created: {obj.name}')

        # Create superuser if none exists
        if not User.objects.filter(is_superuser=True).exists():
            User.objects.create_superuser('admin', 'admin@curated.com', 'admin123')
            self.stdout.write(self.style.SUCCESS('  Created superuser: admin / admin123'))

        self.stdout.write(self.style.SUCCESS('✓ Seeding complete!'))
