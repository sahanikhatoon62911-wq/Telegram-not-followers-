import os

# Bot configuration
BOT_TOKEN = os.getenv("BOT_TOKEN", "8499274464:AAHCQnU8ptnn38S-S6jbFPpRMjp_mmJe1kc")
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "1718154161"))

# Database configuration
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///bot.db")

# Website URLs
TAKIPCIGIR_URL = "https://takipcigir.com"
TAKIPCIKRALI_URL = "https://takipcikrali.com"
TAKIPCIZEN_URL = "https://takipcizen.com"
TAKIPCIKING_URL = "https://takipciking.com"
TAKIPCITIME_URL = "https://takipcitime.com"
TAKIPCIBASE_URL = "https://takipcibase.com"
CANLITAKIPCI_URL = "https://canlitakipci.com"
TAKIPSTAR_URL = "https://takipstar.com"
TAKIPCIKUTUSU_URL = "https://takipcikutusu.com"
TAKIPCIMX_URL = "https://takipcimx.net"
TAKIPCITIME_NET_URL = "https://takipcitime.net"
INSTAMODA_URL = "https://instamoda.org"

# User roles
ROLE_USER = "user"
ROLE_PREMIUM = "premium"
ROLE_PREMIUM_PRO = "premium_pro"
ROLE_ADMIN = "admin"

# Account limits
ACCOUNT_LIMITS = {
    ROLE_USER: 0,
    ROLE_PREMIUM: 10,
    ROLE_PREMIUM_PRO: -1,  # Unlimited
    ROLE_ADMIN: -1  # Unlimited
}

# Delays
SEND_DELAY = 30  # seconds between follower sends
