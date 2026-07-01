import discord
from discord.ext import commands
from utils.embeds import KamEmbeds

class Welcome(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # Initialize tables
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS welcome_settings (
                guild_id INTEGER PRIMARY KEY,
                channel_id INTEGER
            )
        ''')
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS auto_roles (
                guild_id INTEGER PRIMARY KEY,
                role_id INTEGER
            )
        ''')
        await self.bot.db.commit()

    @commands.hybrid_group(name="welcome", invoke_without_command=True, description="Manage welcome settings.")
    async def welcome_group(self, ctx):
        await ctx.send("Use `/welcome set <channel>`, `/welcome test`, or `/welcome test_dm`.", ephemeral=True)

    @welcome_group.command(name="set", description="Set the channel where welcome messages will be sent.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def set_welcome(self, ctx, channel: discord.TextChannel):
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO welcome_settings (guild_id, channel_id) VALUES (?, ?)", 
            (ctx.guild.id, channel.id)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Welcome Channel Set", f"Welcome messages will now be posted in {channel.mention}."))

    @welcome_group.command(name="test", description="Test and preview the public welcome message.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def test_welcome(self, ctx):
        await ctx.send("Sending welcome preview...", ephemeral=True)
        await self.send_welcome_message(ctx.guild, ctx.author, ctx.channel)

    @welcome_group.command(name="test_dm", description="Test and preview the welcome DM guide.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def test_welcome_dm(self, ctx):
        await ctx.send("Sending DM preview to your inbox...", ephemeral=True)
        await self.send_welcome_dm(ctx.guild, ctx.author)

    @commands.hybrid_group(name="autorole", invoke_without_command=True, description="Manage auto-role for new members.")
    async def autorole_group(self, ctx):
        await ctx.send("Use `/autorole set <role>` or `/autorole disable`.", ephemeral=True)

    @autorole_group.command(name="set", description="Set the role awarded automatically to new members.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def set_autorole(self, ctx, role: discord.Role):
        if role.position >= ctx.guild.me.top_role.position:
            await ctx.send(embed=KamEmbeds.error("Role Too High", "I cannot assign this role because it is higher than my highest role in the role hierarchy."), ephemeral=True)
            return

        await self.bot.db.execute(
            "INSERT OR REPLACE INTO auto_roles (guild_id, role_id) VALUES (?, ?)", 
            (ctx.guild.id, role.id)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Auto-Role Set", f"New members will now automatically receive the role {role.mention}."))

    @autorole_group.command(name="disable", description="Disable the auto-role feature.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def disable_autorole(self, ctx):
        await self.bot.db.execute("DELETE FROM auto_roles WHERE guild_id = ?", (ctx.guild.id,))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Auto-Role Disabled", "New members will no longer receive roles automatically upon joining."))

    @commands.Cog.listener()
    async def on_member_join(self, member):
        # Auto-Role
        async with self.bot.db.execute("SELECT role_id FROM auto_roles WHERE guild_id = ?", (member.guild.id,)) as cursor:
            row = await cursor.fetchone()
        if row:
            role = member.guild.get_role(row[0])
            if role:
                try:
                    await member.add_roles(role, reason="Auto-Role assignment on join.")
                except discord.Forbidden:
                    pass

        # Welcome DM
        await self.send_welcome_dm(member.guild, member)

        # Welcome message
        async with self.bot.db.execute("SELECT channel_id FROM welcome_settings WHERE guild_id = ?", (member.guild.id,)) as cursor:
            w_row = await cursor.fetchone()
        if w_row:
            channel = member.guild.get_channel(w_row[0])
            if channel:
                await self.send_welcome_message(member.guild, member, channel)

    async def send_welcome_dm(self, guild, member):
        try:
            dm_embed = discord.Embed(
                title=f"👑 Welcome to KAMFAM, {member.display_name}!",
                description=(
                    f"Yo! We are absolutely stoked to have you join **{guild.name}**!\n\n"
                    f"To get you started with **KAM BOT**, here is a quick guide on how to earn and use **Topics** in the server:\n\n"
                    f"💼 **Earn Topics:**\n"
                    f"• Run `/work` to pick a gaming shift (CoD Clutch Editor, DBD Specialist, Marvel Rivals Analyst, etc.) and complete branching interactive scenarios.\n"
                    f"• Run `/beg` to ask the chat or KamDaTopic for spare change.\n"
                    f"• Complete daily tasks on your `/quest` board.\n\n"
                    f"🎮 **Fun & Games:**\n"
                    f"• Wager your Topics in casino games: `/blackjack`, `/slots`, `/coinflip`, `/highlow`, `/snakeeyes`.\n"
                    f"• Challenge other members to Warzone or Apex 1v1s with `/challenge create <opponent> <game> <wager>`.\n"
                    f"• Adopt, feed, and level up pet companions using `/pet shop` and `/pet buy` (they give passive income multipliers!).\n\n"
                    f"🎙️ **Voice Extras:**\n"
                    f"• Play music in voice channels with `/music play <song name>`.\n"
                    f"• Play funny stream soundboard clips using `/soundboard play <sound>`.\n\n"
                    f"ℹ️ For a complete command list, type **`/help`** in the server!"
                ),
                color=KamEmbeds.GOLD
            )
            if guild.icon:
                dm_embed.set_thumbnail(url=guild.icon.url)
            await member.send(embed=dm_embed)
        except discord.Forbidden:
            pass

    async def send_welcome_message(self, guild, member, channel):
        # Helper to find channel by name
        def get_chan(names):
            for ch in guild.text_channels:
                if any(n.lower() in ch.name.lower() for n in names):
                    return ch
            return None

        # Dynamically lookup key channels in KAMFAM
        rules_ch = get_chan(["rules", "welcome-and-info"])
        announce_ch = get_chan(["announcements", "gaming-updates", "updates"])
        live_ch = get_chan(["live", "posts", "notifications"])
        general_ch = get_chan(["chat", "general", "lounge"])
        bot_ch = get_chan(["bot-commands", "economy", "topics", "commands"])

        # Personable Gamer-themed Description
        desc = (
            f"Yo {member.mention}! Welcome to **KAMFAM**! 👑 We're absolutely stoked to have you join our gaming community!\n\n"
            f"This is the official home of **KamDaTopic**'s stream squad. To get fully set up and join the action, check out these channels:\n\n"
        )

        steps = []
        if rules_ch:
            steps.append(f"📜 **Know the Code:** Read up on server rules in {rules_ch.mention} to keep the vibe clean.")
        else:
            steps.append(f"📜 **Know the Code:** Respect the squad, follow mods, and play nice.")

        if announce_ch:
            steps.append(f"📢 **Stay Posted:** Check {announce_ch.mention} for stream schedules and updates.")

        if live_ch:
            steps.append(f"🔔 **Watch Live:** Never miss a stream! Head to {live_ch.mention} to catch KamDaTopic live in CoD, DBD, and Marvel Rivals.")

        if general_ch or bot_ch:
            ch_mentions = []
            if general_ch: ch_mentions.append(general_ch.mention)
            if bot_ch: ch_mentions.append(bot_ch.mention)
            steps.append(f"💬 **Join the Hype:** Hop into {' or '.join(ch_mentions)} to chat, earn **Topics**, and level up!")

        for idx, step in enumerate(steps, 1):
            desc += f"{idx}️⃣ {step}\n\n"

        desc += f"Grab a seat, get comfy, and let's get it! 🎮🔥"

        embed = discord.Embed(description=desc, color=KamEmbeds.PURPLE)
        embed.set_author(name=f"Initiation Board: {member.display_name}", icon_url=member.display_avatar.url)
        embed.set_thumbnail(url=member.display_avatar.url)
        
        if guild.icon:
            embed.set_footer(text=f"You are member #{guild.member_count} of KAMFAM! 🏆", icon_url=guild.icon.url)
        else:
            embed.set_footer(text=f"You are member #{guild.member_count} of KAMFAM! 🏆")

        await channel.send(content=f"👋 A new gamer has arrived! Welcome {member.mention} to **KAMFAM**! 🎮", embed=embed)

async def setup(bot):
    await bot.add_cog(Welcome(bot))
