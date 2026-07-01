import discord
from discord.ext import commands
from utils.embeds import KamEmbeds

class Characters(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS characters (
                user_id INTEGER,
                guild_id INTEGER,
                name TEXT,
                faction TEXT,
                bio TEXT,
                PRIMARY KEY (user_id, guild_id)
            )
        ''')
        await self.bot.db.commit()

    @commands.hybrid_group(name="character", invoke_without_command=True, description="Manage your custom gaming or RP Character Profile.")
    async def character_group(self, ctx):
        await ctx.send("Use `/character register <name> <faction> <bio>`, `/character view [member]`, or `/character delete`.", ephemeral=True)

    @character_group.command(name="register", description="Register or update your custom gaming / RP character profile.")
    async def register(self, ctx, name: str, faction: str, *, bio: str):
        name = name.strip()
        faction = faction.strip()
        bio = bio.strip()

        await self.bot.db.execute(
            "INSERT OR REPLACE INTO characters (user_id, guild_id, name, faction, bio) VALUES (?, ?, ?, ?, ?)",
            (ctx.author.id, ctx.guild.id, name, faction, bio)
        )
        await self.bot.db.commit()

        embed = discord.Embed(title="🎭 Character Registered!", color=KamEmbeds.GREEN)
        embed.add_field(name="👤 Character Name", value=name, inline=True)
        embed.add_field(name="🏷️ Faction / Alignment / Game", value=faction, inline=True)
        embed.add_field(name="📖 Biography", value=bio, inline=False)
        embed.set_thumbnail(url=ctx.author.display_avatar.url)
        embed.set_footer(text="Use /character view to check your profile at any time.")
        
        await ctx.send(embed=embed)

    @character_group.command(name="view", description="View a member's custom character profile.")
    async def view(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        if member.bot:
            await ctx.send("Bots cannot have RP character profiles.", ephemeral=True)
            return

        async with self.bot.db.execute("SELECT name, faction, bio FROM characters WHERE user_id = ? AND guild_id = ?", (member.id, ctx.guild.id)) as cursor:
            row = await cursor.fetchone()

        if not row:
            if member == ctx.author:
                await ctx.send("❌ You don't have a character registered yet. Use `/character register` to create one!", ephemeral=True)
            else:
                await ctx.send(f"❌ {member.display_name} doesn't have a custom character profile registered.", ephemeral=True)
            return

        name, faction, bio = row
        embed = discord.Embed(title=f"🎭 Character Card: {name}", color=KamEmbeds.PURPLE)
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="👤 Player", value=member.mention, inline=True)
        embed.add_field(name="🏷️ Faction / Alignment / Game", value=faction, inline=True)
        embed.add_field(name="📖 Biography", value=bio, inline=False)
        embed.set_footer(text=f"Requested by {ctx.author.display_name}")

        await ctx.send(embed=embed)

    @character_group.command(name="delete", description="Delete your registered custom character profile.")
    async def delete(self, ctx):
        await self.bot.db.execute("DELETE FROM characters WHERE user_id = ? AND guild_id = ?", (ctx.author.id, ctx.guild.id))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Character Profile Deleted", "Your custom character profile has been successfully deleted."))

async def setup(bot):
    await bot.add_cog(Characters(bot))
