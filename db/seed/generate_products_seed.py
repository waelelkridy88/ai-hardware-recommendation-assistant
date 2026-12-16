"""Generate db/seed/products_seed.sql: a 100-product sample catalog for the mock UAE store.

Why a generator instead of hand-written SQL:
- CPU and GPU tiers come from ONE mapping below, so the same chip always gets the same tier.
- Codes, specs text and image paths are built the same way for every product.
- The data is validated before any SQL is written.

Data honesty: makes, models and chips are real product lines, with plausible configurations
written from general knowledge, not checked one by one against manufacturer sheets.
Prices are ILLUSTRATIVE mock-store prices in AED (VAT included), not live UAE retail prices.

Run:  uv run db/seed/generate_products_seed.py
"""

import re
from decimal import Decimal
from pathlib import Path

CPU_TIERS = {
    # 1 basic
    "Intel Core i3-N305": 1, "Intel Core i3-1315U": 1, "AMD Ryzen 5 7520U": 1,
    # 2 everyday
    "Intel Core i5-1235U": 2, "Intel Core i5-1335U": 2, "Intel Core i7-1355U": 2,
    "Intel Core 7 150U": 2, "Intel Core Ultra 5 125U": 2, "Intel Core Ultra 5 135U": 2,
    "Intel Core Ultra 7 155U": 2, "Intel Core i3-12100": 2,
    "Qualcomm Snapdragon X Plus X1P-64-100": 2,
    # 3 strong
    "Intel Core i5-12450H": 3, "Intel Core i5-12450HX": 3, "Intel Core i5-13420H": 3,
    "Intel Core Ultra 5 125H": 3, "Intel Core Ultra 7 155H": 3, "Intel Core Ultra 7 165H": 3,
    "Intel Core Ultra 7 258V": 3, "Intel Core i7-1360P": 3, "AMD Ryzen 7 7735HS": 3,
    "AMD Ryzen 7 8845HS": 3, "AMD Ryzen 7 250": 3,
    "Qualcomm Snapdragon X Elite X1E-78-100": 3, "Qualcomm Snapdragon X Elite X1E-80-100": 3,
    "Apple M2": 3, "Apple M4": 3,
    "Intel Core i5-13400": 3, "Intel Core i5-13400F": 3, "Intel Core i5-13500": 3,
    "Intel Core i5-14400": 3, "Intel Core i5-14400F": 3,
    # 4 high
    "Intel Core i7-13620H": 4, "Intel Core i7-13650HX": 4, "Intel Core i7-13700H": 4,
    "Intel Core i7-14650HX": 4, "Intel Core i7-14700HX": 4, "AMD Ryzen 9 8945HS": 4,
    "Intel Core Ultra 9 185H": 4, "AMD Ryzen AI 9 HX 370": 4,
    "Apple M4 Pro (12-core CPU)": 4, "Apple M4 Pro (14-core CPU)": 4,
    "Intel Core i7-13700": 4, "Intel Core i7-14700": 4, "Intel Core i7-14700F": 4,
    # 5 top
    "Intel Core i9-14900HX": 5, "Intel Core Ultra 9 275HX": 5,
    "Apple M4 Max (14-core CPU)": 5, "Apple M4 Max (16-core CPU)": 5,
    "Intel Core i9-14900K": 5, "Intel Core i9-14900KF": 5,
}

GPU_TIERS = {
    # 1 basic built-in
    "Intel UHD Graphics": 1, "Intel UHD Graphics 730": 1, "Intel UHD Graphics 770": 1,
    "AMD Radeon 610M": 1,
    # 2 good built-in
    "Intel Iris Xe Graphics": 2, "Intel Graphics": 2, "Intel Arc Graphics": 2,
    "Intel Arc 140V": 2, "AMD Radeon 780M": 2, "Qualcomm Adreno GPU": 2,
    "Apple M2 GPU (8-core)": 2, "Apple M4 GPU (8-core)": 2, "Apple M4 GPU (10-core)": 2,
    # 3 entry dedicated
    "NVIDIA GeForce RTX 2050 Laptop": 3, "NVIDIA GeForce RTX 3050 Laptop": 3,
    "NVIDIA GeForce RTX 4050 Laptop": 3, "NVIDIA GeForce RTX 5050 Laptop": 3,
    "NVIDIA RTX A500 Laptop": 3, "NVIDIA GeForce RTX 3050": 3,
    # 4 mid
    "NVIDIA GeForce RTX 4060 Laptop": 4, "NVIDIA GeForce RTX 4070 Laptop": 4,
    "NVIDIA RTX 2000 Ada Laptop": 4, "NVIDIA RTX 3000 Ada Laptop": 4,
    "NVIDIA GeForce RTX 4060": 4, "NVIDIA GeForce RTX 4060 Ti": 4, "NVIDIA GeForce RTX 4070": 4,
    "NVIDIA RTX 2000 Ada": 4,
    "Apple M4 Pro GPU (16-core)": 4, "Apple M4 Pro GPU (20-core)": 4,
    # 5 high
    "NVIDIA GeForce RTX 4080 Laptop": 5, "NVIDIA GeForce RTX 4090 Laptop": 5,
    "NVIDIA GeForce RTX 5070 Ti Laptop": 5, "NVIDIA GeForce RTX 4070 Super": 5,
    "NVIDIA GeForce RTX 4080 Super": 5, "NVIDIA GeForce RTX 4090": 5, "NVIDIA RTX 4000 Ada": 5,
    "Apple M4 Max GPU (32-core)": 5, "Apple M4 Max GPU (40-core)": 5,
}

# (make, model, sub_model, cpu, gpu, vram_gb, ram_gb, storage_gb, screen_in, weight_kg, price_aed, stock)
LAPTOPS = [
    # Everyday and student
    ("Lenovo", "IdeaPad Slim 3", "15IAN8", "Intel Core i3-N305", "Intel UHD Graphics", None, 8, 256, 15.6, 1.62, 1599, 14),
    ("HP", "15", "fd0000ne", "Intel Core i3-1315U", "Intel UHD Graphics", None, 8, 512, 15.6, 1.59, 1799, 20),
    ("Acer", "Aspire 3", "A315-24P", "AMD Ryzen 5 7520U", "AMD Radeon 610M", None, 8, 512, 15.6, 1.78, 1699, 18),
    ("ASUS", "Vivobook Go 15", "E1504FA", "AMD Ryzen 5 7520U", "AMD Radeon 610M", None, 8, 512, 15.6, 1.63, 1749, 12),
    ("Lenovo", "IdeaPad Slim 3", "15IRU8", "Intel Core i5-1335U", "Intel Iris Xe Graphics", None, 8, 512, 15.6, 1.62, 2299, 16),
    ("HP", "250 G10", None, "Intel Core i5-1335U", "Intel Iris Xe Graphics", None, 8, 512, 15.6, 1.74, 2199, 10),
    ("Dell", "Inspiron 15", "3530", "Intel Core i5-1335U", "Intel Iris Xe Graphics", None, 8, 512, 15.6, 1.65, 2399, 9),
    ("Acer", "Swift Go 14", "SFG14-73", "Intel Core Ultra 5 125H", "Intel Arc Graphics", None, 16, 512, 14.0, 1.30, 3299, 7),
    ("ASUS", "Vivobook 15", "X1504VA", "Intel Core i5-1335U", "Intel Iris Xe Graphics", None, 16, 512, 15.6, 1.70, 2599, 11),
    ("Lenovo", "IdeaPad Slim 5", "14AHP9", "AMD Ryzen 7 8845HS", "AMD Radeon 780M", None, 16, 1024, 14.0, 1.46, 3499, 8),
    ("HP", "Pavilion 15", "eg3000ne", "Intel Core i7-1355U", "Intel Iris Xe Graphics", None, 16, 512, 15.6, 1.75, 3199, 6),
    ("Microsoft", "Surface Laptop Go 3", None, "Intel Core i5-1235U", "Intel Iris Xe Graphics", None, 8, 256, 12.4, 1.13, 2899, 5),
    ("Apple", "MacBook Air 13", "M2", "Apple M2", "Apple M2 GPU (8-core)", None, 16, 256, 13.6, 1.24, 3699, 10),
    ("Apple", "MacBook Air 13", "M4", "Apple M4", "Apple M4 GPU (8-core)", None, 16, 256, 13.6, 1.24, 3999, 15),
    ("Apple", "MacBook Air 15", "M4", "Apple M4", "Apple M4 GPU (10-core)", None, 16, 512, 15.3, 1.51, 5299, 9),
    ("Dell", "Inspiron 14", "5440", "Intel Core 7 150U", "Intel Graphics", None, 16, 512, 14.0, 1.54, 3299, 6),
    ("ASUS", "Vivobook S 16", "S5606MA", "Intel Core Ultra 9 185H", "Intel Arc Graphics", None, 32, 1024, 16.0, 1.50, 4899, 7),
    # Business
    ("Lenovo", "ThinkPad E14", "Gen 6", "Intel Core Ultra 5 125U", "Intel Graphics", None, 16, 512, 14.0, 1.44, 3599, 8),
    ("Lenovo", "ThinkPad T14", "Gen 5", "Intel Core Ultra 7 155U", "Intel Graphics", None, 32, 1024, 14.0, 1.31, 6499, 5),
    ("Lenovo", "ThinkPad X1 Carbon", "Gen 12", "Intel Core Ultra 7 155H", "Intel Arc Graphics", None, 32, 1024, 14.0, 1.09, 8999, 3),
    ("Dell", "Latitude 5450", None, "Intel Core Ultra 5 135U", "Intel Graphics", None, 16, 512, 14.0, 1.39, 4599, 7),
    ("HP", "EliteBook 840", "G11", "Intel Core Ultra 7 155U", "Intel Graphics", None, 32, 1024, 14.0, 1.36, 6999, 4),
    ("HP", "ProBook 450", "G10", "Intel Core i5-1335U", "Intel Iris Xe Graphics", None, 16, 512, 15.6, 1.79, 3399, 9),
    # Premium thin and light
    ("Dell", "XPS 13", "9345", "Qualcomm Snapdragon X Elite X1E-80-100", "Qualcomm Adreno GPU", None, 16, 512, 13.4, 1.19, 5999, 5),
    ("Dell", "XPS 14", "9440", "Intel Core Ultra 7 155H", "NVIDIA GeForce RTX 4050 Laptop", 6, 32, 1024, 14.5, 1.68, 8499, 4),
    ("Microsoft", "Surface Laptop 7", "13.8-inch", "Qualcomm Snapdragon X Plus X1P-64-100", "Qualcomm Adreno GPU", None, 16, 512, 13.8, 1.34, 4799, 6),
    ("ASUS", "Zenbook 14 OLED", "UX3405MA", "Intel Core Ultra 7 155H", "Intel Arc Graphics", None, 16, 1024, 14.0, 1.20, 4699, 8),
    ("ASUS", "Zenbook S 14", "UX5406SA", "Intel Core Ultra 7 258V", "Intel Arc 140V", None, 32, 1024, 14.0, 1.20, 6299, 5),
    ("HP", "Spectre x360 14", "eu0000ne", "Intel Core Ultra 7 155H", "Intel Arc Graphics", None, 16, 1024, 14.0, 1.44, 6999, 3),
    ("Acer", "Swift 14 AI", "SF14-51", "Intel Core Ultra 7 258V", "Intel Arc 140V", None, 32, 1024, 14.0, 1.26, 5499, 0),
    ("Lenovo", "Yoga Slim 7x", "14Q8X9", "Qualcomm Snapdragon X Elite X1E-78-100", "Qualcomm Adreno GPU", None, 16, 1024, 14.5, 1.28, 5299, 6),
    # Gaming
    ("Lenovo", "LOQ 15", "15IRH8", "Intel Core i5-12450H", "NVIDIA GeForce RTX 2050 Laptop", 4, 8, 512, 15.6, 2.40, 2799, 10),
    ("HP", "Victus 15", "fa1000ne", "Intel Core i5-13420H", "NVIDIA GeForce RTX 3050 Laptop", 4, 16, 512, 15.6, 2.29, 3299, 12),
    ("Acer", "Nitro V 15", "ANV15-51", "Intel Core i5-13420H", "NVIDIA GeForce RTX 4050 Laptop", 6, 16, 512, 15.6, 2.10, 3699, 14),
    ("Lenovo", "LOQ 15", "15IAX9", "Intel Core i5-12450HX", "NVIDIA GeForce RTX 4050 Laptop", 6, 16, 512, 15.6, 2.38, 3599, 13),
    ("MSI", "Thin GF63", "12VF", "Intel Core i5-12450H", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 512, 15.6, 1.86, 3999, 9),
    ("ASUS", "TUF Gaming A15", "FA507NV", "AMD Ryzen 7 7735HS", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 512, 15.6, 2.20, 4499, 11),
    ("Lenovo", "LOQ 15", "15AHP10", "AMD Ryzen 7 250", "NVIDIA GeForce RTX 5050 Laptop", 8, 16, 1024, 15.6, 2.38, 4599, 10),
    ("MSI", "Cyborg 15", "A13VF", "Intel Core i7-13620H", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 512, 15.6, 1.98, 4799, 7),
    ("HP", "Victus 16", "s1000ne", "AMD Ryzen 7 8845HS", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 1024, 16.1, 2.31, 4999, 7),
    ("Dell", "G16", "7630", "Intel Core i7-13650HX", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 1024, 16.0, 2.75, 5499, 5),
    ("MSI", "Katana 15", "B13VGK", "Intel Core i7-13620H", "NVIDIA GeForce RTX 4070 Laptop", 8, 16, 1024, 15.6, 2.25, 5799, 0),
    ("ASUS", "ROG Strix G16", "G614JV", "Intel Core i7-13650HX", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 1024, 16.0, 2.50, 5999, 8),
    ("ASUS", "TUF Gaming A16", "FA608WV", "AMD Ryzen AI 9 HX 370", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 1024, 16.0, 2.20, 5999, 5),
    ("Lenovo", "Legion 5", "16IRX9", "Intel Core i7-14650HX", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 1024, 16.0, 2.45, 6299, 6),
    ("Acer", "Predator Helios Neo 16", "PHN16-72", "Intel Core i7-14700HX", "NVIDIA GeForce RTX 4070 Laptop", 8, 16, 1024, 16.0, 2.80, 6999, 6),
    ("HP", "OMEN Transcend 14", "fb0000ne", "Intel Core Ultra 7 155H", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 1024, 14.0, 1.63, 7299, 4),
    ("ASUS", "ROG Zephyrus G14", "GA403UV", "AMD Ryzen 9 8945HS", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 1024, 14.0, 1.50, 7499, 5),
    ("Lenovo", "Legion Pro 5", "16IRX9", "Intel Core i9-14900HX", "NVIDIA GeForce RTX 4070 Laptop", 8, 32, 1024, 16.0, 2.50, 7999, 4),
    ("ASUS", "ROG Zephyrus G16", "GU605MI", "Intel Core Ultra 9 185H", "NVIDIA GeForce RTX 4070 Laptop", 8, 32, 1024, 16.0, 1.85, 9499, 3),
    ("ASUS", "ROG Strix G16", "G615LP", "Intel Core Ultra 9 275HX", "NVIDIA GeForce RTX 5070 Ti Laptop", 12, 32, 1024, 16.0, 2.65, 10999, 3),
    ("MSI", "Raider GE78 HX", "14VHG", "Intel Core i9-14900HX", "NVIDIA GeForce RTX 4080 Laptop", 12, 32, 2048, 17.0, 3.10, 12999, 2),
    ("Razer", "Blade 16", "2024", "Intel Core i9-14900HX", "NVIDIA GeForce RTX 4080 Laptop", 12, 32, 1024, 16.0, 2.45, 13999, 2),
    ("Lenovo", "Legion 9", "16IRX9", "Intel Core i9-14900HX", "NVIDIA GeForce RTX 4090 Laptop", 16, 32, 2048, 16.0, 2.56, 14999, 1),
    ("Alienware", "m18", "R2", "Intel Core i9-14900HX", "NVIDIA GeForce RTX 4090 Laptop", 16, 64, 2048, 18.0, 4.04, 15999, 1),
    # Creators and engineering
    ("Apple", "MacBook Pro 14", "M4", "Apple M4", "Apple M4 GPU (10-core)", None, 16, 512, 14.2, 1.55, 6999, 8),
    ("Apple", "MacBook Pro 14", "M4 Pro", "Apple M4 Pro (12-core CPU)", "Apple M4 Pro GPU (16-core)", None, 24, 512, 14.2, 1.60, 8999, 5),
    ("Apple", "MacBook Pro 16", "M4 Pro", "Apple M4 Pro (14-core CPU)", "Apple M4 Pro GPU (20-core)", None, 24, 512, 16.2, 2.14, 10999, 4),
    ("Apple", "MacBook Pro 16", "M4 Max", "Apple M4 Max (16-core CPU)", "Apple M4 Max GPU (40-core)", None, 48, 1024, 16.2, 2.15, 17499, 1),
    ("Dell", "XPS 16", "9640", "Intel Core Ultra 7 155H", "NVIDIA GeForce RTX 4060 Laptop", 8, 32, 1024, 16.3, 2.13, 10499, 2),
    ("ASUS", "ProArt P16", "H7606WI", "AMD Ryzen AI 9 HX 370", "NVIDIA GeForce RTX 4070 Laptop", 8, 32, 2048, 16.0, 1.85, 11999, 2),
    ("Lenovo", "Yoga Pro 9i", "16IMH9", "Intel Core Ultra 9 185H", "NVIDIA GeForce RTX 4060 Laptop", 8, 32, 1024, 16.0, 2.20, 9999, 3),
    ("HP", "Envy 16", "h1000ne", "Intel Core i7-13700H", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 1024, 16.0, 2.33, 6999, 4),
    ("Acer", "Swift X 14", "SFX14-72G", "Intel Core Ultra 7 155H", "NVIDIA GeForce RTX 4050 Laptop", 6, 16, 1024, 14.5, 1.55, 5999, 5),
    ("Microsoft", "Surface Laptop Studio 2", None, "Intel Core i7-13700H", "NVIDIA GeForce RTX 4050 Laptop", 6, 32, 1024, 14.4, 1.98, 10999, 0),
    ("Dell", "Inspiron 16 Plus", "7640", "Intel Core Ultra 7 155H", "NVIDIA GeForce RTX 4060 Laptop", 8, 16, 1024, 16.0, 2.15, 6499, 6),
    ("Lenovo", "ThinkPad P16s", "Gen 2", "Intel Core i7-1360P", "NVIDIA RTX A500 Laptop", 4, 32, 1024, 16.0, 1.82, 7999, 3),
    ("HP", "ZBook Firefly 16", "G11", "Intel Core Ultra 7 155H", "NVIDIA RTX A500 Laptop", 4, 32, 1024, 16.0, 1.75, 8999, 2),
    ("Dell", "Precision 3591", None, "Intel Core Ultra 7 165H", "NVIDIA RTX 2000 Ada Laptop", 8, 32, 1024, 15.6, 1.88, 10999, 2),
    ("Lenovo", "ThinkPad P1", "Gen 7", "Intel Core Ultra 9 185H", "NVIDIA RTX 3000 Ada Laptop", 8, 64, 2048, 16.0, 1.82, 14999, 1),
]

# Desktops: screen_in and weight_kg are None, except all-in-one desktops.
DESKTOPS = [
    # Home and office
    ("HP", "Pro Tower 290", "G9", "Intel Core i3-12100", "Intel UHD Graphics 730", None, 8, 256, None, None, 1699, 12),
    ("Acer", "Aspire TC", "TC-1780", "Intel Core i5-13400", "Intel UHD Graphics 730", None, 8, 512, None, None, 2199, 11),
    ("Lenovo", "IdeaCentre 3", "07IRB8", "Intel Core i5-13400", "Intel UHD Graphics 730", None, 8, 512, None, None, 2299, 10),
    ("Dell", "Inspiron Desktop", "3030", "Intel Core i5-14400", "Intel UHD Graphics 730", None, 16, 512, None, None, 2799, 8),
    ("Lenovo", "ThinkCentre M70s", "Gen 4", "Intel Core i5-13400", "Intel UHD Graphics 730", None, 16, 512, None, None, 2999, 9),
    ("Dell", "OptiPlex Tower", "7010", "Intel Core i5-13500", "Intel UHD Graphics 770", None, 16, 512, None, None, 3199, 8),
    ("HP", "Pavilion Desktop", "TP01-4000ne", "Intel Core i7-13700", "Intel UHD Graphics 770", None, 16, 1024, None, None, 3499, 6),
    ("Apple", "Mac mini", "M4", "Apple M4", "Apple M4 GPU (10-core)", None, 16, 256, None, None, 2499, 14),
    ("Apple", "Mac mini", "M4 Pro", "Apple M4 Pro (12-core CPU)", "Apple M4 Pro GPU (16-core)", None, 24, 512, None, None, 5999, 4),
    ("Apple", "Mac Studio", "M4 Max", "Apple M4 Max (14-core CPU)", "Apple M4 Max GPU (32-core)", None, 36, 512, None, None, 8499, 2),
    # All-in-one
    ("Apple", "iMac 24", "M4", "Apple M4", "Apple M4 GPU (8-core)", None, 16, 256, 24.0, 4.44, 5499, 6),
    ("HP", "All-in-One 24", "cr0000ne", "Intel Core i5-1335U", "Intel Iris Xe Graphics", None, 8, 512, 23.8, 5.60, 2999, 7),
    ("Lenovo", "IdeaCentre AIO 3", "24IAP7", "Intel Core i5-12450H", "Intel UHD Graphics", None, 8, 512, 23.8, 5.00, 2799, 5),
    # Gaming
    ("HP", "Victus 15L", "TG02-1000ne", "Intel Core i5-13400F", "NVIDIA GeForce RTX 3050", 8, 16, 512, None, None, 3999, 8),
    ("Lenovo", "LOQ Tower", "17IRB8", "Intel Core i5-13400F", "NVIDIA GeForce RTX 4060", 8, 16, 1024, None, None, 4499, 7),
    ("Acer", "Nitro N50", "N50-656", "Intel Core i5-14400F", "NVIDIA GeForce RTX 4060", 8, 16, 1024, None, None, 4599, 6),
    ("MSI", "MAG Infinite S3", "14NUD5", "Intel Core i5-14400F", "NVIDIA GeForce RTX 4060 Ti", 8, 16, 1024, None, None, 5299, 5),
    ("ASUS", "ROG Strix G13CH", "G13CHR", "Intel Core i5-14400F", "NVIDIA GeForce RTX 4060 Ti", 8, 16, 1024, None, None, 5499, 4),
    ("Dell", "XPS Desktop", "8960", "Intel Core i7-14700", "NVIDIA GeForce RTX 4060 Ti", 8, 32, 1024, None, None, 6999, 4),
    ("Acer", "Predator Orion 3000", "PO3-655", "Intel Core i7-14700F", "NVIDIA GeForce RTX 4070", 12, 32, 1024, None, None, 7299, 3),
    ("HP", "OMEN 25L", "GT15-2000ne", "Intel Core i7-14700F", "NVIDIA GeForce RTX 4070", 12, 32, 1024, None, None, 7499, 3),
    ("Lenovo", "Legion Tower 5i", "Gen 8", "Intel Core i7-14700F", "NVIDIA GeForce RTX 4070 Super", 12, 32, 1024, None, None, 7799, 0),
    ("ASUS", "ROG Strix G16CH", "G16CHR", "Intel Core i7-14700F", "NVIDIA GeForce RTX 4070 Super", 12, 32, 1024, None, None, 7999, 4),
    ("Alienware", "Aurora", "R16", "Intel Core i9-14900KF", "NVIDIA GeForce RTX 4080 Super", 16, 32, 2048, None, None, 11999, 2),
    ("Lenovo", "Legion Tower 7i", "Gen 8", "Intel Core i9-14900KF", "NVIDIA GeForce RTX 4090", 24, 64, 2048, None, None, 15999, 1),
    ("HP", "OMEN 45L", "GT22-2000ne", "Intel Core i9-14900K", "NVIDIA GeForce RTX 4090", 24, 64, 2048, None, None, 16999, 0),
    ("MSI", "MEG Trident X2", "14NUI9", "Intel Core i9-14900KF", "NVIDIA GeForce RTX 4090", 24, 64, 2048, None, None, 17999, 1),
    # Workstations (engineering and CAD)
    ("Lenovo", "ThinkStation P3 Tower", None, "Intel Core i7-14700", "NVIDIA RTX 2000 Ada", 16, 32, 1024, None, None, 8499, 2),
    ("Dell", "Precision 3680 Tower", None, "Intel Core i7-14700", "NVIDIA RTX 2000 Ada", 16, 32, 1024, None, None, 8999, 3),
    ("HP", "Z2 Tower", "G9", "Intel Core i9-14900K", "NVIDIA RTX 4000 Ada", 20, 64, 2048, None, None, 14999, 2),
]

OUT = Path(__file__).with_name("products_seed.sql")


def slug(*parts: object) -> str:
    text = "-".join(str(p) for p in parts if p is not None)
    return re.sub(r"[^A-Z0-9]+", "-", text.upper()).strip("-")


def storage_text(gb: int) -> str:
    return f"{gb // 1024} TB" if gb >= 1024 else f"{gb} GB"


def sql(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (int, Decimal)):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def build_rows() -> list[dict]:
    rows, codes = [], set()
    for kind, items in (("laptop", LAPTOPS), ("desktop", DESKTOPS)):
        for make, model, sub, cpu, gpu, vram, ram, storage, screen, weight, price, stock in items:
            assert cpu in CPU_TIERS, f"no tier for CPU {cpu!r}"
            assert gpu in GPU_TIERS, f"no tier for GPU {gpu!r}"
            if kind == "laptop":
                assert screen and weight, f"laptop {model} needs screen and weight"
            assert (vram is None) == (GPU_TIERS[gpu] <= 2 or gpu.startswith("Apple")), f"vram mismatch: {model}"
            assert 1000 <= price <= 20000 and stock >= 0 and ram >= 8 and storage >= 256, f"bad numbers: {model}"
            code = slug(make, model, sub, f"{ram}GB", storage_text(storage).replace(" ", ""))
            assert code not in codes, f"duplicate code {code}"
            codes.add(code)
            gpu_text = f"{gpu} ({vram} GB)" if vram else gpu
            parts = [cpu, f"{ram} GB RAM", f"{storage_text(storage)} SSD", gpu_text]
            if screen:
                parts.append(f"{screen:g}-inch display")
            rows.append(dict(
                code=code, type=kind, make=make, model=model, sub_model=sub,
                specs=" · ".join(parts),
                cpu=cpu, cpu_tier=CPU_TIERS[cpu], gpu=gpu, gpu_tier=GPU_TIERS[gpu], gpu_vram_gb=vram,
                ram_gb=ram, storage_gb=storage, screen_inches=screen, weight_kg=weight,
                price=Decimal(price).quantize(Decimal("0.01")),
                image=f"/images/products/{code.lower()}.jpg", stock=stock,
            ))
    return rows


def main() -> None:
    rows = build_rows()
    assert len(rows) == 100, f"expected 100 products, got {len(rows)}"
    columns = list(rows[0])
    lines = [
        "-- products_seed.sql: 100 sample products for the mock UAE store.",
        "-- GENERATED by db/seed/generate_products_seed.py. Edit the generator, not this file.",
        "-- Makes, models and chips are real product lines; prices are ILLUSTRATIVE AED prices",
        "-- (VAT included), not live UAE retail prices.",
        "--",
        '-- Load:  "C:\\Program Files\\PostgreSQL\\17\\bin\\psql.exe" -U hw_app -d hw_store -v ON_ERROR_STOP=1 -f db/seed/products_seed.sql',
        "",
        "-- The file is UTF-8 (specs use the '·' separator). psql on Windows may default to a",
        "-- Windows code page, which would corrupt non-ASCII text.",
        "SET client_encoding = 'UTF8';",
        "",
        "BEGIN;",
        "TRUNCATE products RESTART IDENTITY;  -- re-running the seed replaces the catalog",
        "",
        f"INSERT INTO products ({', '.join(columns)}) VALUES",
    ]
    values = [f"({', '.join(sql(r[c]) for c in columns)})" for r in rows]
    lines.append(",\n".join(values) + ";")
    lines += ["", "COMMIT;", ""]
    OUT.write_text("\n".join(lines), encoding="utf-8")

    laptops = sum(r["type"] == "laptop" for r in rows)
    print(f"wrote {OUT.name}: {len(rows)} products ({laptops} laptops, {len(rows) - laptops} desktops), "
          f"{sum(r['stock'] == 0 for r in rows)} out of stock, "
          f"prices {min(r['price'] for r in rows)}-{max(r['price'] for r in rows)} AED")


if __name__ == "__main__":
    main()
