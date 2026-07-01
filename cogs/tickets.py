import discord
from discord.ext import commands
import asyncio
from utils.embeds import KamEmbeds

class TicketModal(discord.ui.Modal, title="Open a Support Ticket"):
    subject = discord.ui.TextInput(
        label="Ticket Subject",
        placeholder="Briefly describe the issue or application type...",
        max_length=100
    )
    details = discord.ui.TextInput(
        label="Detailed Description",
        placeholder="Provide all relevant details here...",
        style=discord.TextStyle.paragraph,
        max_length=1000
    )

    def __init__(self, bot, panel_msg_id):
        super().__init__()
        self.bot = bot
        self.panel_msg_id = panel_msg_id

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        
        guild = interaction.guild
        user = interaction.user

        # Create ticket channel overwrites
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            user: discord.PermissionOverwrite(read_messages=True, send_messages=True, embed_links=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_channels=True)
        }

        # Check for staff roles to see the ticket
        for role in guild.roles:
            if role.permissions.manage_messages or role.permissions.administrator:
                overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True, embed_links=True)

        channel_name = f"ticket-{user.name[:15]}"
        try:
            ticket_channel = await guild.create_text_channel(
                name=channel_name,
                overwrites=overwrites,
                topic=f"Ticket opened by {user} (ID: {user.id}) | Subject: {self.subject.value}"
            )
        except Exception as e:
            await interaction.followup.send(f"❌ Failed to create ticket channel: {e}", ephemeral=True)
            return

        # Write to db
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO tickets (channel_id, guild_id, user_id, panel_message_id, status) VALUES (?, ?, ?, ?, 'open')",
            (ticket_channel.id, guild.id, user.id, self.panel_msg_id)
        )
        await self.bot.db.commit()

        # Send info embed in the new channel
        embed = discord.Embed(
            title=f"✉️ Ticket: {self.subject.value}",
            description=f"Welcome {user.mention} to your support/application channel. Staff will be with you shortly.",
            color=KamEmbeds.TEAL
        )
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.add_field(name="👤 Opened By", value=f"{user.mention} ({user.id})", inline=True)
        embed.add_field(name="📄 Description", value=self.details.value, inline=False)
        embed.set_footer(text="Use the buttons below to manage this ticket.")

        view = TicketStaffControlsView(self.bot, ticket_channel.id)
        await ticket_channel.send(content=f"{user.mention} | Support Team", embed=embed, view=view)
        await interaction.followup.send(f"✅ Ticket channel created: {ticket_channel.mention}", ephemeral=True)

class TicketPanelBtnView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Open Ticket", style=discord.ButtonStyle.primary, emoji="✉️", custom_id="open_ticket_btn")
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(TicketModal(self.bot, interaction.message.id))

class TicketStaffControlsView(discord.ui.View):
    def __init__(self, bot, channel_id):
        super().__init__(timeout=None)
        self.bot = bot
        self.channel_id = channel_id

    @discord.ui.button(label="Claim Ticket", style=discord.ButtonStyle.success, emoji="🙋‍♂️", custom_id="claim_ticket_btn")
    async def claim_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not (interaction.user.guild_permissions.manage_messages or interaction.user.guild_permissions.administrator):
            await interaction.response.send_message("❌ Only staff members can claim tickets.", ephemeral=True)
            return

        button.disabled = True
        button.label = f"Claimed by {interaction.user.display_name}"
        await interaction.response.edit_message(view=self)
        await interaction.channel.send(embed=KamEmbeds.success("Ticket Claimed", f"This ticket has been claimed by {interaction.user.mention}."))

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="close_ticket_btn")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Staff or the user who opened the ticket can close
        is_owner = False
        async with self.bot.db.execute("SELECT user_id FROM tickets WHERE channel_id = ?", (interaction.channel.id,)) as cursor:
            row = await cursor.fetchone()
            if row and row[0] == interaction.user.id:
                is_owner = True

        if not (interaction.user.guild_permissions.manage_messages or interaction.user.guild_permissions.administrator or is_owner):
            await interaction.response.send_message("❌ Only staff or the ticket creator can close this ticket.", ephemeral=True)
            return

        await interaction.response.send_message("🔒 Closing ticket and cleaning up in 5 seconds...")
        await self.bot.db.execute("UPDATE tickets SET status = 'closed' WHERE channel_id = ?", (interaction.channel.id,))
        await self.bot.db.commit()

        await asyncio.sleep(5)
        try:
            await interaction.channel.delete()
        except Exception:
            pass

class Tickets(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(TicketPanelBtnView(self.bot))

    @commands.hybrid_command(name="ticket_setup", description="Setup a ticket/application panel in a channel.")
    @commands.has_permissions(administrator=True)
    async def ticket_setup(self, ctx, channel: discord.TextChannel, title: str = "Support Panel", *, description: str = "Need assistance or applying for a role? Click the button below to open a ticket!"):
        embed = discord.Embed(
            title=f"✉️ {title}",
            description=description,
            color=KamEmbeds.PURPLE
        )
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        embed.set_footer(text="KAMFAM Support & Moderation")

        view = TicketPanelBtnView(self.bot)
        panel_msg = await channel.send(embed=embed, view=view)
        
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO ticket_panels (message_id, channel_id, guild_id, title, description) VALUES (?, ?, ?, ?, ?)",
            (panel_msg.id, channel.id, ctx.guild.id, title, description)
        )
        await self.bot.db.commit()

        await ctx.send(f"✅ Ticket panel setup completed in {channel.mention}!", ephemeral=True)

async def setup(bot):
    await bot.add_cog(Tickets(bot))
