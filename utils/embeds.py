import discord
import datetime

class KamEmbeds:
    PURPLE = 0x8a2be2
    GOLD = 0xffd700
    RED = 0xff4d4d
    GREEN = 0x2ed573
    TEAL = 0x00d2d3

    @staticmethod
    def _base(title, description, color, thumbnail=None):
        embed = discord.Embed(title=title, description=description, color=color)
        embed.timestamp = datetime.datetime.utcnow()
        if thumbnail:
            embed.set_thumbnail(url=thumbnail)
        return embed

    @staticmethod
    def success(title, description, thumbnail=None):
        return KamEmbeds._base(f"✅ {title}", description, KamEmbeds.GREEN, thumbnail)

    @staticmethod
    def error(title, description, thumbnail=None):
        return KamEmbeds._base(f"❌ {title}", description, KamEmbeds.RED, thumbnail)

    @staticmethod
    def info(title, description, thumbnail=None):
        return KamEmbeds._base(f"ℹ️ {title}", description, KamEmbeds.TEAL, thumbnail)

    @staticmethod
    def warning(title, description, thumbnail=None):
        return KamEmbeds._base(f"⚠️ {title}", description, KamEmbeds.GOLD, thumbnail)

    @staticmethod
    def default(title, description, thumbnail=None):
        return KamEmbeds._base(title, description, KamEmbeds.PURPLE, thumbnail)
