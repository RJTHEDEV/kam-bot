import discord
from discord.ext import commands
import random
import time
import datetime
from utils.embeds import KamEmbeds

LEVEL_UP_MESSAGES = [
    "🎉 **Level Up!** Way to go, {user}! You've reached Level {level}!",
    "🚀 **Boom!** {user} just hit Level {level}! Keep soaring!",
    "🌟 **Shining Bright!** {user}, you're now Level {level}!",
    "🔥 **On Fire!** {user} crushed it and reached Level {level}!",
    "💪 **Stronger!** {user} is now Level {level}! Unstoppable!",
    "👑 **Royalty!** {user} has climbed to Level {level}!",
    "⚡ **Electric!** {user} powered up to Level {level}!",
    "🏆 **Champion!** {user} takes the trophy at Level {level}!",
    "🤖 **Beep Boop!** {user} upgraded to Level {level}!",
    "🔮 **Destiny!** {user} was meant to be Level {level}!"
]

class XP(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.voice_tracking = {} # {user_id: join_time}
        self.last_xp_time = {}   # {user_id: last_xp_timestamp}

    async def get_user_db(self, user_id, guild_id):
        async with self.bot.db.execute("SELECT pledges, bank, level, xp, last_daily, last_weekly, daily_streak FROM users WHERE user_id = ? AND guild_id = ?", (user_id, guild_id)) as cursor:
            row = await cursor.fetchone()
        if not row:
            await self.bot.db.execute("INSERT INTO users (user_id, guild_id, pledges, bank, level, xp) VALUES (?, ?, 0, 0, 1, 0)", (user_id, guild_id))
            await self.bot.db.commit()
            return 0, 0, 1, 0, None, None, 0
        return row

    async def add_xp(self, member, amount):
        if member.bot:
            return

        pledges, bank, level, xp, last_daily, last_weekly, streak = await self.get_user_db(member.id, member.guild.id)
        
        new_xp = xp + amount
        xp_needed = level * 500
        leveled_up = False
        
        while new_xp >= xp_needed:
            new_xp -= xp_needed
            level += 1
            xp_needed = level * 500
            leveled_up = True
            
        await self.bot.db.execute(
            "UPDATE users SET xp = ?, level = ? WHERE user_id = ? AND guild_id = ?",
            (new_xp, level, member.id, member.guild.id)
        )
        await self.bot.db.commit()
        
        if leveled_up:
            # Reward: level * 100 Topics
            reward = level * 100
            await self.bot.db.execute(
                "UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?",
                (reward, member.id, member.guild.id)
            )
            await self.bot.db.commit()
            
            # Get level up announcement channel
            async with self.bot.db.execute("SELECT level_up_channel_id FROM guild_settings WHERE guild_id = ?", (member.guild.id,)) as cursor:
                settings_row = await cursor.fetchone()
            
            channel = None
            if settings_row and settings_row[0]:
                channel = member.guild.get_channel(settings_row[0])
            if not channel:
                # Fallback to current text channels if possible, or member's guild system channel
                channel = member.guild.system_channel
                
            if channel:
                base_msg = random.choice(LEVEL_UP_MESSAGES).format(user=member.mention, level=level)
                embed = discord.Embed(
                    title="📈 Level Up!",
                    description=f"{base_msg}\n\nYou've been rewarded **{reward} Topics**!",
                    color=KamEmbeds.TEAL
                )
                embed.set_thumbnail(url=member.display_avatar.url)
                try:
                    await channel.send(embed=embed)
                except discord.Forbidden:
                    pass

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
            
        # Check if any tracked streamer is currently live in this guild
        is_live_stream = False
        async with self.bot.db.execute("SELECT 1 FROM twitch_alerts WHERE guild_id = ? AND is_live = 1 LIMIT 1", (message.guild.id,)) as cursor:
            if await cursor.fetchone():
                is_live_stream = True
        if not is_live_stream:
            async with self.bot.db.execute("SELECT 1 FROM kick_alerts WHERE guild_id = ? AND is_live = 1 LIMIT 1", (message.guild.id,)) as cursor:
                if await cursor.fetchone():
                    is_live_stream = True
        if not is_live_stream:
            async with self.bot.db.execute("SELECT 1 FROM tiktok_alerts WHERE guild_id = ? AND is_live = 1 LIMIT 1", (message.guild.id,)) as cursor:
                if await cursor.fetchone():
                    is_live_stream = True

        multiplier = 2 if is_live_stream else 1
        
        # XP Cooldown: 60s
        now = time.time()
        last_time = self.last_xp_time.get(message.author.id, 0)
        
        if now - last_time >= 60:
            xp_amount = random.randint(10, 20) * multiplier
            await self.add_xp(message.author, xp_amount)
            self.last_xp_time[message.author.id] = now
            
        # Random Topics drop (Chat engagement reward: 8% chance)
        if random.random() < 0.08:
            pledge_drop = random.randint(5, 15) * multiplier
            await self.bot.db.execute(
                "UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?",
                (pledge_drop, message.author.id, message.guild.id)
            )
            await self.bot.db.commit()

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction, user):
        if user.bot or not reaction.message.guild:
            return
        # 5 XP for active reaction engagement
        await self.add_xp(user, 5)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if member.bot or not member.guild:
            return

        # Joined VC
        if before.channel is None and after.channel is not None:
            self.voice_tracking[member.id] = time.time()
            
        # Left VC
        elif before.channel is not None and after.channel is None:
            if member.id in self.voice_tracking:
                join_time = self.voice_tracking.pop(member.id, None)
                if join_time:
                    duration = time.time() - join_time
                    minutes = int(duration / 60)
                    
                    if minutes > 0:
                        # Check live multiplier
                        is_live_stream = False
                        async with self.bot.db.execute("SELECT 1 FROM twitch_alerts WHERE guild_id = ? AND is_live = 1 LIMIT 1", (member.guild.id,)) as cursor:
                            if await cursor.fetchone():
                                is_live_stream = True
                        if not is_live_stream:
                            async with self.bot.db.execute("SELECT 1 FROM kick_alerts WHERE guild_id = ? AND is_live = 1 LIMIT 1", (member.guild.id,)) as cursor:
                                if await cursor.fetchone():
                                    is_live_stream = True

                        multiplier = 2 if is_live_stream else 1
                        
                        xp_reward = minutes * 2 * multiplier
                        pledge_reward = minutes * 3 * multiplier
                        
                        await self.add_xp(member, xp_reward)
                        await self.bot.db.execute(
                            "UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?",
                            (pledge_reward, member.id, member.guild.id)
                        )
                        await self.bot.db.commit()

    @commands.hybrid_command(name="profile", description="View your detailed user profile with card-style layout.")
    async def profile(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        if member.bot:
            await ctx.send("Bots do not have profiles.", ephemeral=True)
            return

        await ctx.defer()
        
        pledges, bank, level, xp, last_daily, last_weekly, streak = await self.get_user_db(member.id, ctx.guild.id)
        
        xp_needed = level * 500
        percent = min(100, int((xp / xp_needed) * 100))
        # Create a beautiful visual progress bar
        bars = int(percent / 10)
        progress_bar = "🟩" * bars + "⬛" * (10 - bars)

        embed = discord.Embed(title=f"👤 Profile Card: {member.display_name}", color=KamEmbeds.PURPLE)
        embed.set_thumbnail(url=member.display_avatar.url)
        
        embed.add_field(name="🪙 Wallet Balance", value=f"{pledges:,} Topics", inline=True)
        embed.add_field(name="🏦 Bank Balance", value=f"{bank:,} Topics", inline=True)
        embed.add_field(name="💰 Net Worth", value=f"{pledges + bank:,} Topics", inline=True)
        
        embed.add_field(name="📈 Level Progress", value=f"**Level {level}**\n{progress_bar} ({percent}%)\n*{xp:,} / {xp_needed:,} XP*", inline=False)
        
        # Details
        streak_text = f"🔥 {streak} days" if streak > 0 else "None"
        embed.add_field(name="🔥 Daily Streak", value=streak_text, inline=True)
        
        roles_list = [role.mention for role in member.roles[1:4]] # Top 3 custom roles
        roles_text = ", ".join(roles_list) if roles_list else "None"
        embed.add_field(name="🏷️ Key Roles", value=roles_text, inline=True)

        # Pet Companion Info
        pet_emojis = {
            "dog": "🐶", "cat": "🐱", "dragon": "🐉", "monkey": "🐵", "penguin": "🐧", "tiger": "🐯", "parrot": "🦜"
        }
        async with self.bot.db.execute("SELECT pet_type, name, level, last_fed FROM pets WHERE user_id = ? AND guild_id = ?", (member.id, ctx.guild.id)) as pet_cursor:
            pet_rows = await pet_cursor.fetchall()
        
        if pet_rows:
            pet_details = []
            for p_type, pet_name, pet_level, last_fed in pet_rows:
                emoji = pet_emojis.get(p_type, "🐾")
                last_fed_dt = datetime.datetime.fromisoformat(last_fed)
                hours_since_fed = (datetime.datetime.utcnow() - last_fed_dt).total_seconds() / 3600
                hunger = max(0, 100 - int(hours_since_fed * 5))
                pet_details.append(f"{emoji} **{pet_name}** (Lvl {pet_level} {p_type.title()} | {hunger}% Full)")
            embed.add_field(name="🐾 Active Pet Companions", value="\n".join(pet_details), inline=False)
        
        embed.set_footer(text=f"Requested by {ctx.author.display_name}")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="compare", description="Compare your progression and wallet stats with another user.")
    async def compare(self, ctx, target: discord.Member):
        if target.bot or target == ctx.author:
            await ctx.send("Invalid user for comparison.", ephemeral=True)
            return

        await ctx.defer()

        p1, b1, l1, x1, _, _, s1 = await self.get_user_db(ctx.author.id, ctx.guild.id)
        p2, b2, l2, x2, _, _, s2 = await self.get_user_db(target.id, ctx.guild.id)

        n1 = p1 + b1
        n2 = p2 + b2

        def win_marker(v1, v2):
            if v1 > v2: return "👑", ""
            if v2 > v1: return "", "👑"
            return "", ""

        m_level = win_marker(l1, l2)
        m_xp = win_marker(x1, x2)
        m_net = win_marker(n1, n2)
        m_streak = win_marker(s1, s2)

        embed = discord.Embed(title=f"⚔️ Comparison: {ctx.author.display_name} vs {target.display_name}", color=KamEmbeds.TEAL)
        embed.add_field(name="Metric", value="**Level**\n**Remaining XP**\n**Net Worth**\n**Daily Streak**", inline=True)
        embed.add_field(name=ctx.author.display_name, value=f"{m_level[0]} Level {l1}\n{m_xp[0]} {x1} XP\n{m_net[0]} {n1:,}\n{m_streak[0]} {s1} days", inline=True)
        embed.add_field(name=target.display_name, value=f"{m_level[1]} Level {l2}\n{m_xp[1]} {x2} XP\n{m_net[1]} {n2:,}\n{m_streak[1]} {s2} days", inline=True)

        await ctx.send(embed=embed)

async def setup(bot):
    await bot.add_cog(XP(bot))
