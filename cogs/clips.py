import discord
from discord.ext import commands
import datetime
from utils.embeds import KamEmbeds

class ClipReviewView(discord.ui.View):
    def __init__(self, cog, clip_id):
        super().__init__(timeout=None) # Persistent view
        self.cog = cog
        self.clip_id = clip_id

    @discord.ui.button(label="Approve 🔥", style=discord.ButtonStyle.success, custom_id="clip_approve")
    async def btn_approve(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Check permissions
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message("You do not have permission to review clips.", ephemeral=True)
            return

        # Fetch clip details
        async with self.cog.bot.db.execute(
            "SELECT user_id, clip_url, description, status FROM clips WHERE id = ? AND guild_id = ?", 
            (self.clip_id, interaction.guild.id)
        ) as cursor:
            clip = await cursor.fetchone()

        if not clip or clip[3] != "pending":
            await interaction.response.send_message("This clip has already been reviewed or does not exist.", ephemeral=True)
            return

        submitter_id, clip_url, description, _ = clip

        # Fetch settings
        async with self.cog.bot.db.execute(
            "SELECT showcase_channel_id, reward_amount FROM clip_settings WHERE guild_id = ?",
            (interaction.guild.id,)
        ) as cursor:
            settings = await cursor.fetchone()

        showcase_channel_id = settings[0] if settings else None
        reward_amount = settings[1] if settings else 500

        # Award topics
        # Ensure user exists in database first
        async with self.cog.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (submitter_id, interaction.guild.id)) as cursor:
            if await cursor.fetchone():
                await self.cog.bot.db.execute(
                    "UPDATE users SET pledges = pledges + ? WHERE user_id = ? AND guild_id = ?",
                    (reward_amount, submitter_id, interaction.guild.id)
                )

        # Update status
        await self.cog.bot.db.execute("UPDATE clips SET status = 'approved' WHERE id = ?", (self.clip_id,))
        await self.cog.bot.db.commit()

        # Disable buttons
        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)

        await interaction.response.send_message(f"✅ Clip #{self.clip_id} approved! Submit or award complete.", ephemeral=True)

        # Post to showcase channel
        if showcase_channel_id:
            showcase_channel = interaction.guild.get_channel(showcase_channel_id)
            if showcase_channel:
                submitter = interaction.guild.get_member(submitter_id)
                sub_name = submitter.mention if submitter else f"User ID: {submitter_id}"
                
                embed = discord.Embed(
                    title="🎬 Community Clip of the Day!",
                    description=f"**Submitted by:** {sub_name}\n"
                                f"**Description:** {description or 'No description provided.'}\n\n"
                                f"🔗 **Watch Clip Here:** {clip_url}",
                    color=KamEmbeds.GOLD
                )
                if submitter:
                    embed.set_thumbnail(url=submitter.display_avatar.url)
                embed.set_footer(text=f"Submitted Clip #{self.clip_id} | Earned {reward_amount} Topics")
                
                await showcase_channel.send(content=f"🔥 Check out this clip from {sub_name}!", embed=embed)

        # DM Submitter
        submitter = interaction.guild.get_member(submitter_id)
        if submitter:
            try:
                dm_embed = discord.Embed(
                    title="🔥 Clip Approved!",
                    description=f"Your clip submission was approved by our moderators for **{interaction.guild.name}**!\n\n"
                                f"You have been awarded **{reward_amount} Topics** in your wallet. Keep clipping!",
                    color=KamEmbeds.GREEN
                )
                await submitter.send(embed=dm_embed)
            except discord.Forbidden:
                pass

    @discord.ui.button(label="Reject ❌", style=discord.ButtonStyle.danger, custom_id="clip_reject")
    async def btn_reject(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message("You do not have permission to review clips.", ephemeral=True)
            return

        async with self.cog.bot.db.execute(
            "SELECT user_id, status FROM clips WHERE id = ? AND guild_id = ?", 
            (self.clip_id, interaction.guild.id)
        ) as cursor:
            clip = await cursor.fetchone()

        if not clip or clip[1] != "pending":
            await interaction.response.send_message("This clip has already been reviewed or does not exist.", ephemeral=True)
            return

        submitter_id, _ = clip

        # Update status
        await self.cog.bot.db.execute("UPDATE clips SET status = 'rejected' WHERE id = ?", (self.clip_id,))
        await self.cog.bot.db.commit()

        # Disable buttons
        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)

        await interaction.response.send_message(f"❌ Clip #{self.clip_id} rejected.", ephemeral=True)

        # DM Submitter
        submitter = interaction.guild.get_member(submitter_id)
        if submitter:
            try:
                dm_embed = discord.Embed(
                    title="❌ Clip Submission Rejected",
                    description=f"Your clip submission (Clip #{self.clip_id}) was reviewed and rejected by our moderation squad on **{interaction.guild.name}**.\n\n"
                                f"Please ensure your clips meet server guidelines and are high-quality highlights before submitting again!",
                    color=KamEmbeds.RED
                )
                await submitter.send(embed=dm_embed)
            except discord.Forbidden:
                pass


class Clips(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # Create database tables
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS clips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER,
                user_id INTEGER,
                clip_url TEXT,
                description TEXT,
                status TEXT, -- 'pending', 'approved', 'rejected'
                submitted_at TEXT,
                message_id INTEGER
            )
        ''')
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS clip_settings (
                guild_id INTEGER PRIMARY KEY,
                review_channel_id INTEGER,
                showcase_channel_id INTEGER,
                reward_amount INTEGER DEFAULT 500
            )
        ''')
        await self.bot.db.commit()

    @commands.hybrid_group(name="clip", invoke_without_command=True, description="Submit highlights and clips.")
    async def clip_group(self, ctx):
        await ctx.send("Use `/clip submit <url> [description]` or `/clip config` administrative commands.", ephemeral=True)

    @clip_group.command(name="submit", description="Submit a Twitch, YouTube, or Kick clip highlight.")
    async def submit_clip(self, ctx, url: str, description: str = None):
        # Validate URL briefly
        if not any(domain in url.lower() for domain in ["twitch.tv", "youtube.com", "youtu.be", "kick.com", "tiktok.com"]):
            await ctx.send(embed=KamEmbeds.error("Invalid Link", "Please submit a valid link from Twitch, Kick, TikTok, or YouTube."), ephemeral=True)
            return

        # Fetch settings
        async with self.bot.db.execute(
            "SELECT review_channel_id FROM clip_settings WHERE guild_id = ?",
            (ctx.guild.id,)
        ) as cursor:
            row = await cursor.fetchone()

        if not row or not row[0]:
            await ctx.send(embed=KamEmbeds.error("Clips Unconfigured", "The moderator review channel is not set up yet. Please ask an Admin to run `/clip config review`."), ephemeral=True)
            return

        review_channel_id = row[0]
        review_channel = ctx.guild.get_channel(review_channel_id)

        if not review_channel:
            await ctx.send(embed=KamEmbeds.error("Channel Error", "The configured moderator review channel could not be found."), ephemeral=True)
            return

        # Save to DB
        submitted_at = datetime.datetime.now().isoformat()
        cursor = await self.bot.db.execute(
            "INSERT INTO clips (guild_id, user_id, clip_url, description, status, submitted_at) VALUES (?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, ctx.author.id, url, description, "pending", submitted_at)
        )
        clip_id = cursor.lastrowid
        await self.bot.db.commit()

        # Send review request
        review_embed = discord.Embed(
            title=f"🎬 Clip Submission #{clip_id}",
            description=f"**Submitter:** {ctx.author.mention} ({ctx.author.id})\n"
                        f"**Description:** {description or 'None provided.'}\n\n"
                        f"🔗 **Link:** {url}",
            color=KamEmbeds.PURPLE
        )
        review_embed.set_thumbnail(url=ctx.author.display_avatar.url)
        review_embed.set_footer(text="Please approve or reject this clip using the options below.")

        view = ClipReviewView(self, clip_id)
        msg = await review_channel.send(embed=review_embed, view=view)

        # Update message ID in DB
        await self.bot.db.execute("UPDATE clips SET message_id = ? WHERE id = ?", (msg.id, clip_id))
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "Clip Submitted!", 
            f"Your clip has been sent to our stream moderation squad for review. (Submission ID: #{clip_id})"
        ))

    @clip_group.group(name="config", description="Configure clip settings.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def config_group(self, ctx):
        await ctx.send("Use `/clip config review`, `/clip config showcase`, or `/clip config reward`.", ephemeral=True)

    @config_group.command(name="review", description="Set the channel where moderator review cards are sent.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def config_review(self, ctx, channel: discord.TextChannel):
        await self.bot.db.execute(
            "INSERT INTO clip_settings (guild_id, review_channel_id) VALUES (?, ?) ON CONFLICT(guild_id) DO UPDATE SET review_channel_id = excluded.review_channel_id",
            (ctx.guild.id, channel.id)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Review Channel Configured", f"Clip review cards will be sent to {channel.mention}."))

    @config_group.command(name="showcase", description="Set the public channel where approved clips are showcased.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def config_showcase(self, ctx, channel: discord.TextChannel):
        await self.bot.db.execute(
            "INSERT INTO clip_settings (guild_id, showcase_channel_id) VALUES (?, ?) ON CONFLICT(guild_id) DO UPDATE SET showcase_channel_id = excluded.showcase_channel_id",
            (ctx.guild.id, channel.id)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Showcase Channel Configured", f"Approved showcase clips will be posted to {channel.mention}."))

    @config_group.command(name="reward", description="Set the Topic reward payout for approved clips.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def config_reward(self, ctx, amount: int):
        if amount < 0:
            await ctx.send("Reward amount cannot be negative.", ephemeral=True)
            return

        await self.bot.db.execute(
            "INSERT INTO clip_settings (guild_id, reward_amount) VALUES (?, ?) ON CONFLICT(guild_id) DO UPDATE SET reward_amount = excluded.reward_amount",
            (ctx.guild.id, amount)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Reward Configured", f"Users will receive **{amount:,} Topics** for each approved clip submission."))

async def setup(bot):
    await bot.add_cog(Clips(bot))
