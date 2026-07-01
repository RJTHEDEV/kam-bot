import discord
from discord.ext import commands
import datetime
import time
from utils.embeds import KamEmbeds
from utils.permissions import has_kam_admin

class AutoMod(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.message_cache = {}  # {user_id: [(timestamp, msg_content), ...]}

    @commands.hybrid_group(name="automod", invoke_without_command=True, description="Configure AutoMod settings for the server.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def automod(self, ctx):
        await ctx.send("Use `/automod view`, `/automod blockword`, `/automod removeword`, `/automod punishment`, or `/automod toggle`.", ephemeral=True)

    async def get_settings(self, guild_id):
        async with self.bot.db.execute(
            "SELECT banned_words, anti_spam, anti_caps, punishment FROM automod_settings WHERE guild_id = ?",
            (guild_id,)
        ) as cursor:
            row = await cursor.fetchone()
        
        if not row:
            await self.bot.db.execute("INSERT OR IGNORE INTO automod_settings (guild_id) VALUES (?)", (guild_id,))
            await self.bot.db.commit()
            return "", 1, 1, 'warn'
        return row

    @automod.command(name="view", description="View the current AutoMod settings.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def view_settings(self, ctx):
        banned_words, anti_spam, anti_caps, punishment = await self.get_settings(ctx.guild.id)
        
        words_list = [w.strip() for w in banned_words.split(",") if w.strip()] if banned_words else []
        words_text = ", ".join(f"`{w}`" for w in words_list) if words_list else "*None*"

        embed = discord.Embed(title="🛡️ AutoMod Status Dashboard", color=KamEmbeds.PURPLE)
        embed.set_thumbnail(url=ctx.guild.icon.url if ctx.guild.icon else None)
        
        embed.add_field(name="🚨 Anti-Spam", value="🟢 Enabled" if anti_spam else "🔴 Disabled", inline=True)
        embed.add_field(name="🔠 Anti-Caps", value="🟢 Enabled" if anti_caps else "🔴 Disabled", inline=True)
        embed.add_field(name="⚡ Punishment Level", value=f"`{punishment.upper()}`", inline=True)
        
        # Format word list to prevent embed overflow
        if len(words_text) > 1024:
            words_text = words_text[:1020] + "..."
        embed.add_field(name="🚫 Blocked Words List", value=words_text, inline=False)
        
        await ctx.send(embed=embed)

    @automod.command(name="blockword", description="Add a word to the server word filter.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def blockword(self, ctx, word: str):
        word = word.lower().strip()
        if not word:
            await ctx.send(embed=KamEmbeds.error("AutoMod Error", "Please provide a valid word."), ephemeral=True)
            return

        banned_words, anti_spam, anti_caps, punishment = await self.get_settings(ctx.guild.id)
        words = [w.strip() for w in banned_words.split(",") if w.strip()] if banned_words else []
        
        if word in words:
            await ctx.send(embed=KamEmbeds.warning("Already Blocked", f"`{word}` is already in the blocked words filter."), ephemeral=True)
            return

        words.append(word)
        new_words_str = ",".join(words)

        await self.bot.db.execute(
            "UPDATE automod_settings SET banned_words = ? WHERE guild_id = ?",
            (new_words_str, ctx.guild.id)
        )
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success("Word Added", f"Added `{word}` to the AutoMod word filter."))

    @automod.command(name="removeword", description="Remove a word from the server word filter.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def removeword(self, ctx, word: str):
        word = word.lower().strip()
        banned_words, anti_spam, anti_caps, punishment = await self.get_settings(ctx.guild.id)
        words = [w.strip() for w in banned_words.split(",") if w.strip()] if banned_words else []

        if word not in words:
            await ctx.send(embed=KamEmbeds.error("Not Found", f"`{word}` is not currently blocked."), ephemeral=True)
            return

        words.remove(word)
        new_words_str = ",".join(words)

        await self.bot.db.execute(
            "UPDATE automod_settings SET banned_words = ? WHERE guild_id = ?",
            (new_words_str, ctx.guild.id)
        )
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success("Word Removed", f"Removed `{word}` from the AutoMod word filter."))

    @automod.command(name="punishment", description="Set the punishment level for word infractions.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    @discord.app_commands.choices(choice=[
        discord.app_commands.Choice(name="Warn", value="warn"),
        discord.app_commands.Choice(name="Mute (10m)", value="mute"),
        discord.app_commands.Choice(name="Delete Only", value="none")
    ])
    async def punishment_cmd(self, ctx, choice: discord.app_commands.Choice[str]):
        await self.get_settings(ctx.guild.id) # Ensure entry exists
        await self.bot.db.execute(
            "UPDATE automod_settings SET punishment = ? WHERE guild_id = ?",
            (choice.value, ctx.guild.id)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Punishment Updated", f"AutoMod punishment level set to: **{choice.name}**"))

    @automod.command(name="toggle", description="Toggle anti-spam or anti-caps modules.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    @discord.app_commands.choices(module=[
        discord.app_commands.Choice(name="Anti-Spam", value="spam"),
        discord.app_commands.Choice(name="Anti-Caps", value="caps")
    ])
    async def toggle_cmd(self, ctx, module: discord.app_commands.Choice[str], enabled: bool):
        await self.get_settings(ctx.guild.id) # Ensure entry exists
        column = "anti_spam" if module.value == "spam" else "anti_caps"
        val = 1 if enabled else 0

        await self.bot.db.execute(
            f"UPDATE automod_settings SET {column} = ? WHERE guild_id = ?",
            (val, ctx.guild.id)
        )
        await self.bot.db.commit()

        state = "enabled" if enabled else "disabled"
        await ctx.send(embed=KamEmbeds.success("Module Toggled", f"Successfully **{state}** the **{module.name}** filter."))

    async def log_mod_action(self, guild, embed):
        async with self.bot.db.execute("SELECT log_channel_id FROM guild_settings WHERE guild_id = ?", (guild.id,)) as cursor:
            row = await cursor.fetchone()
        if row and row[0]:
            channel = guild.get_channel(row[0])
            if channel:
                try:
                    await channel.send(embed=embed)
                except:
                    pass

    async def _punish(self, member, guild, reason, punishment_type):
        mod_cog = self.bot.get_cog("Moderation")
        if punishment_type == "warn" and mod_cog:
            await mod_cog.add_infraction(guild.id, member.id, guild.me.id, "Warn", f"AutoMod: {reason}")
            try:
                await member.send(f"⚠️ You were warned by AutoMod in **{guild.name}**: {reason}")
            except:
                pass
        elif punishment_type == "mute":
            try:
                duration = datetime.timedelta(minutes=10)
                await member.timeout(duration, reason=f"AutoMod: {reason}")
                if mod_cog:
                    await mod_cog.add_infraction(guild.id, member.id, guild.me.id, "Mute", f"AutoMod: {reason} (10m Timeout)")
                try:
                    await member.send(f"🚫 You were timed out for 10 minutes by AutoMod in **{guild.name}**: {reason}")
                except:
                    pass
            except:
                pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return

        # Do not moderate server administrators or bot managers
        if message.author.guild_permissions.administrator:
            return

        banned_words, anti_spam, anti_caps, punishment = await self.get_settings(message.guild.id)
        content_lower = message.content.lower()

        # 1. Banned Words Check
        if banned_words:
            words = [w.strip() for w in banned_words.split(",") if w.strip()]
            for word in words:
                if word in content_lower:
                    try:
                        await message.delete()
                    except:
                        pass
                    
                    await self._punish(message.author, message.guild, f"Banned word usage ('{word}')", punishment)
                    
                    try:
                        await message.channel.send(f"⚠️ {message.author.mention}, that language is not allowed in this server!", delete_after=5)
                    except:
                        pass
                        
                    # Send to mod-log
                    log_embed = KamEmbeds.error("AutoMod Flag: Banned Word", f"Message deleted from {message.author.mention} in {message.channel.mention}.")
                    log_embed.add_field(name="User", value=f"{message.author} ({message.author.id})", inline=True)
                    log_embed.add_field(name="Detected Word", value=f"`{word}`", inline=True)
                    log_embed.add_field(name="Message Snippet", value=f"||{message.content[:500]}||", inline=False)
                    await self.log_mod_action(message.guild, log_embed)
                    return

        # 2. Anti-Spam Check (5 messages within 5 seconds)
        if anti_spam:
            now = time.time()
            user_history = self.message_cache.setdefault(message.author.id, [])
            user_history.append(now)
            
            # Clean up old timestamps (older than 5s)
            user_history = [t for t in user_history if now - t <= 5]
            self.message_cache[message.author.id] = user_history

            if len(user_history) >= 5:
                # Spam detected
                try:
                    await message.delete()
                except:
                    pass
                
                await self._punish(message.author, message.guild, "Chat spamming", "mute") # Always mute for spamming
                
                try:
                    await message.channel.send(f"⚠️ {message.author.mention}, please stop spamming! You have been timed out.", delete_after=5)
                except:
                    pass

                log_embed = KamEmbeds.error("AutoMod Flag: Chat Spamming", f"Timeout applied to {message.author.mention} for chat spam.")
                log_embed.add_field(name="User", value=f"{message.author} ({message.author.id})", inline=True)
                log_embed.add_field(name="Trigger", value="Sent 5+ messages in 5 seconds.", inline=True)
                await self.log_mod_action(message.guild, log_embed)
                return

        # 3. Anti-Caps Check (if length > 10 and caps > 75%)
        if anti_caps and len(message.content) > 10:
            letters = [c for c in message.content if c.isalpha()]
            if letters:
                caps = sum(1 for c in letters if c.isupper())
                ratio = caps / len(letters)
                if ratio > 0.75:
                    try:
                        await message.delete()
                    except:
                        pass
                    
                    try:
                        await message.channel.send(f"⚠️ {message.author.mention}, please do not type in excessive ALL CAPS.", delete_after=5)
                    except:
                        pass
                    
                    log_embed = KamEmbeds.warning("AutoMod Flag: Excessive Caps", f"Message deleted from {message.author.mention} in {message.channel.mention}.")
                    log_embed.add_field(name="User", value=f"{message.author} ({message.author.id})", inline=True)
                    log_embed.add_field(name="Caps Ratio", value=f"{int(ratio*100)}%", inline=True)
                    log_embed.add_field(name="Message Snippet", value=f"`{message.content[:500]}`", inline=False)
                    await self.log_mod_action(message.guild, log_embed)
                    return

async def setup(bot):
    await bot.add_cog(AutoMod(bot))
