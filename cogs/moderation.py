import discord
from discord.ext import commands
import datetime
import asyncio
import re
from utils.embeds import KamEmbeds
from utils.permissions import has_kam_admin

class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.sniped_messages = {}
        self.unban_loop = None

    async def cog_load(self):
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS tempbans (
                guild_id INTEGER,
                user_id INTEGER,
                unban_time TEXT,
                PRIMARY KEY (guild_id, user_id)
            )
        ''')
        await self.bot.db.commit()
        self.unban_loop = self.bot.loop.create_task(self.tempban_check_loop())

    def cog_unload(self):
        if self.unban_loop:
            self.unban_loop.cancel()

    async def tempban_check_loop(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                now = datetime.datetime.utcnow().isoformat()
                async with self.bot.db.execute(
                    "SELECT guild_id, user_id FROM tempbans WHERE unban_time <= ?",
                    (now,)
                ) as cursor:
                    expired = await cursor.fetchall()
                
                for guild_id, user_id in expired:
                    guild = self.bot.get_guild(guild_id)
                    if guild:
                        try:
                            # Fetch user objects
                            user = await self.bot.fetch_user(user_id)
                            await guild.unban(user, reason="Tempban expired.")
                            # Log it
                            log_embed = KamEmbeds.success("Tempban Expired", f"Automatically unbanned **{user.mention}** (tempban expired).")
                            await self.log_mod_action(guild, log_embed)
                        except Exception as e:
                            pass
                    
                    await self.bot.db.execute("DELETE FROM tempbans WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
                    await self.bot.db.commit()
            except Exception as e:
                pass
            
            await asyncio.sleep(60)

    @commands.hybrid_group(name="mod", invoke_without_command=True, description="Moderation commands.")
    async def mod(self, ctx):
        await ctx.send("Use `/mod <action>`", ephemeral=True)

    async def log_mod_action(self, guild, embed):
        """Send the log embed to the configured logging channel."""
        async with self.bot.db.execute("SELECT log_channel_id FROM guild_settings WHERE guild_id = ?", (guild.id,)) as cursor:
            row = await cursor.fetchone()
        if row and row[0]:
            channel = guild.get_channel(row[0])
            if channel:
                try:
                    await channel.send(embed=embed)
                except Exception:
                    pass

    async def add_infraction(self, guild_id, user_id, mod_id, inf_type, reason):
        timestamp = datetime.datetime.utcnow().isoformat()
        await self.bot.db.execute(
            "INSERT INTO warnings (guild_id, user_id, mod_id, type, reason, timestamp) VALUES (?, ?, ?, ?, ?, ?)", 
            (guild_id, user_id, mod_id, inf_type, reason, timestamp)
        )
        await self.bot.db.commit()

    @mod.command(name="kick", description="Kick a member from the server.")
    @discord.app_commands.default_permissions(kick_members=True)
    @commands.has_permissions(kick_members=True)
    async def kick(self, ctx, member: discord.Member, *, reason: str = "No reason provided"):
        if member.id == ctx.author.id:
            await ctx.send("You cannot kick yourself.", ephemeral=True)
            return
        if member.top_role >= ctx.author.top_role and ctx.guild.owner_id != ctx.author.id:
            await ctx.send("You cannot kick someone with an equal or higher role than you.", ephemeral=True)
            return

        try:
            await member.kick(reason=reason)
        except discord.Forbidden:
            await ctx.send("I do not have permissions to kick this member.", ephemeral=True)
            return

        await self.add_infraction(ctx.guild.id, member.id, ctx.author.id, "Kick", reason)
        
        embed = KamEmbeds.warning("Member Kicked", f"**{member.mention}** has been kicked from the server.")
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.set_footer(text=f"Responsible Moderator: {ctx.author}")
        
        await ctx.send(embed=embed)
        await self.log_mod_action(ctx.guild, embed)

    @mod.command(name="ban", description="Ban a member from the server.")
    @discord.app_commands.default_permissions(ban_members=True)
    @commands.has_permissions(ban_members=True)
    async def ban(self, ctx, member: discord.Member, *, reason: str = "No reason provided"):
        if member.id == ctx.author.id:
            await ctx.send("You cannot ban yourself.", ephemeral=True)
            return
        if member.top_role >= ctx.author.top_role and ctx.guild.owner_id != ctx.author.id:
            await ctx.send("You cannot ban someone with an equal or higher role than you.", ephemeral=True)
            return

        try:
            await member.ban(reason=reason)
        except discord.Forbidden:
            await ctx.send("I do not have permissions to ban this member.", ephemeral=True)
            return

        await self.add_infraction(ctx.guild.id, member.id, ctx.author.id, "Ban", reason)

        embed = KamEmbeds.error("Member Banned", f"**{member.mention}** has been banned from the server.")
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.set_footer(text=f"Responsible Moderator: {ctx.author}")
        
        await ctx.send(embed=embed)
        await self.log_mod_action(ctx.guild, embed)

    @commands.hybrid_command(name="mute", description="Timeout/mute a member in the server.")
    @discord.app_commands.default_permissions(moderate_members=True)
    @commands.has_permissions(moderate_members=True)
    async def mute(self, ctx, member: discord.Member, duration: str, *, reason: str = "No reason provided"):
        if member.id == ctx.author.id:
            await ctx.send("You cannot mute yourself.", ephemeral=True)
            return
        if member.top_role >= ctx.author.top_role and ctx.guild.owner_id != ctx.author.id:
            await ctx.send("You cannot mute someone with an equal or higher role than you.", ephemeral=True)
            return

        # Parse duration (e.g., 10m, 1h, 1d)
        unit = duration[-1].lower()
        try:
            val = int(duration[:-1])
        except ValueError:
            await ctx.send("Invalid duration format. Use e.g. `10m`, `1h`, `3d`.", ephemeral=True)
            return

        if unit == 'm':
            delta = datetime.timedelta(minutes=val)
        elif unit == 'h':
            delta = datetime.timedelta(hours=val)
        elif unit == 'd':
            delta = datetime.timedelta(days=val)
        else:
            await ctx.send("Invalid unit. Use `m` (minutes), `h` (hours), or `d` (days).", ephemeral=True)
            return

        try:
            await member.timeout(delta, reason=reason)
        except discord.Forbidden:
            await ctx.send("I do not have permissions to timeout this member.", ephemeral=True)
            return

        await self.add_infraction(ctx.guild.id, member.id, ctx.author.id, "Mute", reason)

        embed = KamEmbeds.warning("Member Muted", f"**{member.mention}** has been timed out for **{duration}**.")
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.set_footer(text=f"Responsible Moderator: {ctx.author}")
        
        await ctx.send(embed=embed)
        await self.log_mod_action(ctx.guild, embed)

    @mod.command(name="unmute", description="Remove timeout/mute from a member.")
    @discord.app_commands.default_permissions(moderate_members=True)
    @commands.has_permissions(moderate_members=True)
    async def unmute(self, ctx, member: discord.Member):
        try:
            await member.timeout(None)
        except discord.Forbidden:
            await ctx.send("I do not have permissions to modify this member's timeout.", ephemeral=True)
            return

        embed = KamEmbeds.success("Member Unmuted", f"Successfully removed timeout from **{member.mention}**.")
        await ctx.send(embed=embed)
        await self.log_mod_action(ctx.guild, embed)

    @mod.command(name="warn", description="Warn a member and issue an infraction.")
    @discord.app_commands.default_permissions(manage_messages=True)
    @commands.has_permissions(manage_messages=True)
    async def warn(self, ctx, member: discord.Member, *, reason: str = "No reason provided"):
        if member.bot:
            await ctx.send("You cannot warn bot users.", ephemeral=True)
            return
        if member.id == ctx.author.id:
            await ctx.send("You cannot warn yourself.", ephemeral=True)
            return
        if member.top_role >= ctx.author.top_role and ctx.guild.owner_id != ctx.author.id:
            await ctx.send("You cannot warn someone with an equal or higher role than you.", ephemeral=True)
            return

        await self.add_infraction(ctx.guild.id, member.id, ctx.author.id, "Warn", reason)
        
        embed = KamEmbeds.warning("Infraction Issued", f"**{member.mention}** has received a formal warning.")
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.set_footer(text=f"Responsible Moderator: {ctx.author}")
        
        await ctx.send(embed=embed)
        
        try:
            await member.send(f"⚠️ You were warned in **{ctx.guild.name}**: {reason}")
        except discord.Forbidden:
            pass
        
        await self.log_mod_action(ctx.guild, embed)

        # Automated Warning Threshold Check
        async with self.bot.db.execute("SELECT COUNT(*) FROM warnings WHERE guild_id = ? AND user_id = ? AND type = 'Warn'", (ctx.guild.id, member.id)) as cursor:
            row = await cursor.fetchone()
            warn_count = row[0] if row else 0
        
        if warn_count > 0 and warn_count % 3 == 0:
            duration = datetime.timedelta(hours=2)
            try:
                await member.timeout(duration, reason="Automated Action: Reached warning threshold")
                auto_embed = KamEmbeds.error("Automated Action", f"**{member.mention}** has been automatically timed out for 2 hours due to accumulating **{warn_count}** warnings.")
                await ctx.send(embed=auto_embed)
                await self.log_mod_action(ctx.guild, auto_embed)
            except Exception as e:
                await ctx.send(f"⚠️ Failed to apply automated timeout: {e}", delete_after=5)

    @mod.command(name="purge", description="Clear messages from the current channel.")
    @discord.app_commands.default_permissions(manage_messages=True)
    @commands.has_permissions(manage_messages=True)
    async def purge(self, ctx, amount: str):
        if amount.lower() == "all":
            # Nuke the channel
            msg = await ctx.send("🧨 Nuke sequence initiated. Re-cloning channel...")
            await asyncio.sleep(1.5)
            
            new_channel = await ctx.channel.clone(reason=f"Channel purged/nuked by {ctx.author}")
            await new_channel.edit(position=ctx.channel.position)
            await ctx.channel.delete()
            
            embed = discord.Embed(
                title="💥 Channel Purged",
                description=f"This channel was completely wiped and re-created by {ctx.author.mention}.",
                color=KamEmbeds.RED
            )
            embed.set_image(url="https://media.giphy.com/media/HhTXt43pk1I1W/giphy.gif")
            await new_channel.send(embed=embed)
            
            log_embed = KamEmbeds.error("Channel Nuked", f"Channel **#{new_channel.name}** was completely purged/re-created by **{ctx.author}**.")
            await self.log_mod_action(ctx.guild, log_embed)
            return

        try:
            amt = int(amount)
        except ValueError:
            await ctx.send("❌ Please specify a number or type `all`.", ephemeral=True)
            return

        if amt <= 0 or amt > 1000:
            await ctx.send("❌ Amount must be between 1 and 1000.", ephemeral=True)
            return
        
        await ctx.defer(ephemeral=True)
        deleted = await ctx.channel.purge(limit=amt + (1 if not ctx.interaction else 0))
        
        embed = KamEmbeds.success("Purge Complete", f"Successfully cleared **{len(deleted)}** messages.")
        msg = await ctx.send(embed=embed)
        if not ctx.interaction:
            await msg.delete(delay=5)
            
        await self.log_mod_action(ctx.guild, KamEmbeds.info("Messages Purged", f"**{ctx.author}** purged **{len(deleted)}** messages in **#{ctx.channel.name}**."))

    @mod.command(name="slowmode", description="Set slowmode delay for the current channel.")
    @discord.app_commands.default_permissions(manage_channels=True)
    @commands.has_permissions(manage_channels=True)
    async def slowmode(self, ctx, seconds: int):
        if seconds < 0:
            await ctx.send("Slowmode cannot be negative.", ephemeral=True)
            return
        await ctx.channel.edit(slowmode_delay=seconds)
        embed = KamEmbeds.success("Slowmode Configured", f"Slowmode has been set to **{seconds}** seconds.")
        await ctx.send(embed=embed)
        await self.log_mod_action(ctx.guild, embed)

    @commands.hybrid_command(name="softban", description="Ban and immediately unban a member to wipe their recent messages.")
    @discord.app_commands.default_permissions(ban_members=True)
    @commands.has_permissions(ban_members=True)
    async def softban(self, ctx, member: discord.Member, *, reason: str = "No reason provided"):
        if member.id == ctx.author.id:
            await ctx.send("You cannot softban yourself.", ephemeral=True)
            return
        if member.top_role >= ctx.author.top_role and ctx.guild.owner_id != ctx.author.id:
            await ctx.send("You cannot softban someone with an equal or higher role than you.", ephemeral=True)
            return

        try:
            await member.ban(reason=f"Softban: {reason}", delete_message_days=1)
            await ctx.guild.unban(member, reason="Softban automatic release")
        except discord.Forbidden:
            await ctx.send("I do not have permissions to perform this action.", ephemeral=True)
            return

        await self.add_infraction(ctx.guild.id, member.id, ctx.author.id, "Softban", reason)

        embed = KamEmbeds.warning("Member Softbanned", f"**{member.mention}** was softbanned (kicked and message history cleared).")
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.set_footer(text=f"Responsible Moderator: {ctx.author}")
        await ctx.send(embed=embed)
        await self.log_mod_action(ctx.guild, embed)

    @mod.command(name="unban", description="Unban a user by their user ID.")
    @discord.app_commands.default_permissions(ban_members=True)
    @commands.has_permissions(ban_members=True)
    async def unban(self, ctx, user_id: str, *, reason: str = "No reason provided"):
        try:
            uid = int(user_id)
            user = await self.bot.fetch_user(uid)
            await ctx.guild.unban(user, reason=reason)
            embed = KamEmbeds.success("User Unbanned", f"Successfully unbanned **{user.mention}**.")
            await ctx.send(embed=embed)
            await self.log_mod_action(ctx.guild, embed)
        except discord.NotFound:
            await ctx.send("User was not found or is not banned.", ephemeral=True)
        except ValueError:
            await ctx.send("Invalid user ID. Make sure it's a numeric ID.", ephemeral=True)

    @mod.command(name="nick", description="Change a member's nickname.")
    @discord.app_commands.default_permissions(manage_nicknames=True)
    @commands.has_permissions(manage_nicknames=True)
    async def nick(self, ctx, member: discord.Member, *, nickname: str = None):
        if member.top_role >= ctx.author.top_role and ctx.author.id != ctx.guild.owner_id:
            await ctx.send("You cannot change this user's nickname.", ephemeral=True)
            return
            
        try:
            await member.edit(nick=nickname)
            action = f"changed to **{nickname}**" if nickname else "reset to default"
            embed = KamEmbeds.success("Nickname Updated", f"**{member.mention}**'s nickname was {action}.")
            await ctx.send(embed=embed)
            await self.log_mod_action(ctx.guild, embed)
        except discord.Forbidden:
            await ctx.send("I do not have permissions to edit this member's nickname.", ephemeral=True)

    @mod.command(name="lockdown", description="Lockdown the current channel, preventing default members from typing.")
    @discord.app_commands.default_permissions(manage_channels=True)
    @commands.has_permissions(manage_channels=True)
    async def lockdown(self, ctx):
        try:
            await ctx.channel.set_permissions(ctx.guild.default_role, send_messages=False)
            embed = KamEmbeds.error("🔒 Lockdown", "This channel is now locked. Default members cannot post messages.")
            await ctx.send(embed=embed)
            await self.log_mod_action(ctx.guild, embed)
        except discord.Forbidden:
            await ctx.send("I do not have permissions to lock this channel.", ephemeral=True)

    @mod.command(name="unlock", description="Unlock the current channel.")
    @discord.app_commands.default_permissions(manage_channels=True)
    @commands.has_permissions(manage_channels=True)
    async def unlock(self, ctx):
        try:
            await ctx.channel.set_permissions(ctx.guild.default_role, send_messages=None)
            embed = KamEmbeds.success("🔓 Unlocked", "This channel is now unlocked. Permissions have been reset to default.")
            await ctx.send(embed=embed)
            await self.log_mod_action(ctx.guild, embed)
        except discord.Forbidden:
            await ctx.send("I do not have permissions to unlock this channel.", ephemeral=True)

    @commands.hybrid_command(name="snipe", description="Snipe the most recently deleted message in this channel.")
    @discord.app_commands.default_permissions(manage_messages=True)
    @commands.has_permissions(manage_messages=True)
    async def snipe(self, ctx):
        if ctx.channel.id not in self.sniped_messages:
            await ctx.send("No message to snipe in this channel.", ephemeral=True)
            return
        
        msg_data = self.sniped_messages[ctx.channel.id]
        embed = discord.Embed(description=msg_data['content'], color=KamEmbeds.TEAL, timestamp=msg_data['time'])
        embed.set_author(name=msg_data['author'].display_name, icon_url=msg_data['author'].display_avatar.url)
        embed.set_footer(text="Sniped Message")
        
        await ctx.send(embed=embed)

    @commands.Cog.listener()
    async def on_message_delete(self, message):
        if message.author.bot or not message.guild:
            return
        self.sniped_messages[message.channel.id] = {
            'content': message.content,
            'author': message.author,
            'time': message.created_at
        }

    @mod.command(name="history", description="Check warning and infraction history for a user.")
    @discord.app_commands.default_permissions(manage_messages=True)
    @commands.has_permissions(manage_messages=True)
    async def history(self, ctx, member: discord.Member):
        async with self.bot.db.execute("SELECT id, type, reason, mod_id, timestamp FROM warnings WHERE guild_id = ? AND user_id = ? ORDER BY id DESC LIMIT 10", (ctx.guild.id, member.id)) as cursor:
            rows = await cursor.fetchall()
        
        if not rows:
            await ctx.send(embed=KamEmbeds.info("Infraction History", f"{member.mention} has clean records! No infractions found."))
            return

        embed = discord.Embed(title=f"📋 Infraction History: {member}", color=KamEmbeds.PURPLE)
        embed.set_thumbnail(url=member.display_avatar.url)
        
        for inf_id, type_val, reason, mod_id, timestamp in rows:
            mod = ctx.guild.get_member(mod_id)
            mod_name = mod.name if mod else f"ID: {mod_id}"
            date = timestamp.split('T')[0]
            embed.add_field(name=f"Infraction #{inf_id} - [{type_val}] ({date})", value=f"**Reason:** {reason}\n**Mod:** {mod_name}", inline=False)
        
        await ctx.send(embed=embed)

    @mod.command(name="delwarn", description="Delete a warning/infraction by its Infraction ID.")
    @discord.app_commands.default_permissions(manage_messages=True)
    @commands.has_permissions(manage_messages=True)
    async def delwarn(self, ctx, infraction_id: int):
        async with self.bot.db.execute("SELECT user_id, type FROM warnings WHERE id = ? AND guild_id = ?", (infraction_id, ctx.guild.id)) as cursor:
            row = await cursor.fetchone()
        
        if not row:
            await ctx.send(embed=KamEmbeds.error("Not Found", f"No infraction found with ID `#{infraction_id}` in this server."), ephemeral=True)
            return

        user_id, inf_type = row
        await self.bot.db.execute("DELETE FROM warnings WHERE id = ?", (infraction_id,))
        await self.bot.db.commit()

        user = await self.bot.fetch_user(user_id)
        user_mention = user.mention if user else f"User ID {user_id}"

        embed = KamEmbeds.success("Infraction Deleted", f"Successfully deleted infraction **#{infraction_id}** ({inf_type}) for {user_mention}.")
        await ctx.send(embed=embed)
        await self.log_mod_action(ctx.guild, embed)

    @mod.command(name="clearwarns", description="Clear all warnings and infractions for a user.")
    @discord.app_commands.default_permissions(manage_messages=True)
    @commands.has_permissions(manage_messages=True)
    async def clearwarns(self, ctx, member: discord.Member):
        async with self.bot.db.execute("SELECT COUNT(*) FROM warnings WHERE guild_id = ? AND user_id = ?", (ctx.guild.id, member.id)) as cursor:
            row = await cursor.fetchone()
            count = row[0] if row else 0

        if count == 0:
            await ctx.send(embed=KamEmbeds.info("Clear Infractions", f"**{member.mention}** has no infractions to clear."), ephemeral=True)
            return

        await self.bot.db.execute("DELETE FROM warnings WHERE guild_id = ? AND user_id = ?", (ctx.guild.id, member.id))
        await self.bot.db.commit()

        embed = KamEmbeds.success("Infractions Wiped", f"Wiped **{count}** infraction(s) for **{member.mention}**.")
        await ctx.send(embed=embed)
        await self.log_mod_action(ctx.guild, embed)

    @mod.command(name="tempban", description="Temporarily ban a member from the server.")
    @discord.app_commands.default_permissions(ban_members=True)
    @commands.has_permissions(ban_members=True)
    async def tempban(self, ctx, member: discord.Member, duration: str, *, reason: str = "No reason provided"):
        if member.id == ctx.author.id:
            await ctx.send("You cannot tempban yourself.", ephemeral=True)
            return
        if member.top_role >= ctx.author.top_role and ctx.guild.owner_id != ctx.author.id:
            await ctx.send("You cannot tempban someone with an equal or higher role than you.", ephemeral=True)
            return

        # Parse duration (e.g. 10m, 1h, 3d)
        unit = duration[-1].lower()
        try:
            val = int(duration[:-1])
        except ValueError:
            await ctx.send("Invalid duration format. Use e.g. `10m`, `1h`, `3d`.", ephemeral=True)
            return

        if unit == 'm':
            delta = datetime.timedelta(minutes=val)
        elif unit == 'h':
            delta = datetime.timedelta(hours=val)
        elif unit == 'd':
            delta = datetime.timedelta(days=val)
        else:
            await ctx.send("Invalid unit. Use `m` (minutes), `h` (hours), or `d` (days).", ephemeral=True)
            return

        unban_time = (datetime.datetime.utcnow() + delta).isoformat()

        try:
            await member.ban(reason=f"Tempban for {duration}: {reason}")
        except discord.Forbidden:
            await ctx.send("I do not have permissions to ban this member.", ephemeral=True)
            return

        # Save to warnings table
        await self.add_infraction(ctx.guild.id, member.id, ctx.author.id, f"Tempban ({duration})", reason)

        # Save to tempbans table
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO tempbans (guild_id, user_id, unban_time) VALUES (?, ?, ?)",
            (ctx.guild.id, member.id, unban_time)
        )
        await self.bot.db.commit()

        embed = KamEmbeds.error("Member Tempbanned", f"**{member.mention}** has been tempbanned for **{duration}**.")
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.add_field(name="Unban Time", value=f"<t:{int((datetime.datetime.utcnow() + delta).timestamp())}:F>", inline=False)
        embed.set_footer(text=f"Responsible Moderator: {ctx.author}")
        
        await ctx.send(embed=embed)
        await self.log_mod_action(ctx.guild, embed)

    @commands.hybrid_group(name="role", description="Manage guild member roles.")
    @discord.app_commands.default_permissions(manage_roles=True)
    @commands.has_permissions(manage_roles=True)
    async def role_cmd(self, ctx):
        await ctx.send("Use `/role all add` or `/role all remove`.", ephemeral=True)

    @role_cmd.group(name="all", description="Bulk role management commands.")
    @discord.app_commands.default_permissions(manage_roles=True)
    @commands.has_permissions(manage_roles=True)
    async def role_all(self, ctx):
        pass

    @role_all.command(name="add", description="Add a role to all humans in the server.")
    @discord.app_commands.default_permissions(manage_roles=True)
    @commands.has_permissions(manage_roles=True)
    async def role_all_add(self, ctx, role: discord.Role):
        await ctx.defer()
        count = 0
        for member in ctx.guild.members:
            if not member.bot and role not in member.roles:
                try:
                    await member.add_roles(role)
                    count += 1
                    await asyncio.sleep(0.1) # Prevent rate limits
                except:
                    pass
        await ctx.send(embed=KamEmbeds.success("Bulk Roles Updated", f"Successfully added {role.mention} to **{count}** members."))

    @role_all.command(name="remove", description="Remove a role from all humans in the server.")
    @discord.app_commands.default_permissions(manage_roles=True)
    @commands.has_permissions(manage_roles=True)
    async def role_all_remove(self, ctx, role: discord.Role):
        await ctx.defer()
        count = 0
        for member in ctx.guild.members:
            if not member.bot and role in member.roles:
                try:
                    await member.remove_roles(role)
                    count += 1
                    await asyncio.sleep(0.1)
                except:
                    pass
        await ctx.send(embed=KamEmbeds.success("Bulk Roles Updated", f"Successfully removed {role.mention} from **{count}** members."))

    @commands.hybrid_command(name="say", aliases=["announce"], description="Admin: Make the bot announce/say a message.")
    @discord.app_commands.default_permissions(administrator=True)
    @has_kam_admin()
    async def say(self, ctx, *, message: str = None, attachment: discord.Attachment = None):
        target_channel = ctx.channel
        content = message

        if content:
            # Check for <#123456789> channel mention prefix
            match = re.match(r"^<#(\d+)>\s*(.*)", content)
            if match:
                try:
                    channel_id = int(match.group(1))
                    channel = ctx.guild.get_channel(channel_id)
                    if channel and isinstance(channel, discord.TextChannel):
                        target_channel = channel
                        content = match.group(2)
                except:
                    pass

        if ctx.interaction is None:
            try:
                await ctx.message.delete()
            except:
                pass
        else:
            await ctx.send("Message sent.", ephemeral=True)

        files = []
        if attachment:
            files.append(await attachment.to_file())
        if ctx.message and ctx.message.attachments:
            for a in ctx.message.attachments:
                files.append(await a.to_file())

        if not content and not files:
             await ctx.send("Please provide a message or an attachment.", ephemeral=True)
             return

        await target_channel.send(content=content, files=files)

    # --- Sticky Roles Implementation ---
    @commands.Cog.listener()
    async def on_member_remove(self, member):
        role_ids = [str(r.id) for r in member.roles if r.name != "@everyone"]
        if role_ids:
            await self.bot.db.execute(
                "INSERT OR REPLACE INTO sticky_roles (guild_id, user_id, role_ids) VALUES (?, ?, ?)", 
                (member.guild.id, member.id, ",".join(role_ids))
            )
            await self.bot.db.commit()

    @commands.Cog.listener()
    async def on_member_join(self, member):
        async with self.bot.db.execute("SELECT role_ids FROM sticky_roles WHERE guild_id = ? AND user_id = ?", (member.guild.id, member.id)) as cursor:
            row = await cursor.fetchone()
        
        if row:
            role_ids = row[0].split(",")
            roles_to_add = []
            for r_id in role_ids:
                role = member.guild.get_role(int(r_id))
                if role:
                    roles_to_add.append(role)
            
            if roles_to_add:
                try:
                    await member.add_roles(*roles_to_add)
                except discord.Forbidden:
                    pass

    # --- Auto-Moderation Filter ---
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return

        async with self.bot.db.execute("SELECT banned_words, anti_spam FROM automod_settings WHERE guild_id = ?", (message.guild.id,)) as cursor:
            row = await cursor.fetchone()
        
        if not row:
            return

        banned_words_str, anti_spam = row
        if not banned_words_str:
            return

        banned_words = [w.strip().lower() for w in banned_words_str.split(",") if w.strip()]
        content = message.content.lower()

        for word in banned_words:
            if word in content:
                try:
                    await message.delete()
                    await message.channel.send(f"{message.author.mention}, that language is not allowed in this server!", delete_after=5)
                    
                    # Log it
                    log_embed = KamEmbeds.error("Auto-Mod Flag", f"Message from **{message.author}** was deleted due to filtered content.")
                    log_embed.add_field(name="User", value=message.author.mention, inline=True)
                    log_embed.add_field(name="Channel", value=message.channel.mention, inline=True)
                    log_embed.add_field(name="Filtered Content", value=f"||{message.content}||", inline=False)
                    await self.log_mod_action(message.guild, log_embed)
                    return
                except:
                    pass

async def setup(bot):
    await bot.add_cog(Moderation(bot))
