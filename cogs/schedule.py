import discord
from discord.ext import commands
from utils.embeds import KamEmbeds

class Schedule(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS schedule_subscriptions (
                event_id INTEGER,
                user_id INTEGER,
                PRIMARY KEY (event_id, user_id)
            )
        ''')
        await self.bot.db.commit()

    @commands.hybrid_group(name="schedule", invoke_without_command=True, description="View and manage the streaming schedule.")
    async def schedule_group(self, ctx):
        await ctx.send("Use `/schedule view`, `/schedule add`, `/schedule remove`, `/schedule subscribe`, or `/schedule trigger`.", ephemeral=True)

    @schedule_group.command(name="add", description="Add an event to the streaming schedule.")
    @commands.has_permissions(administrator=True)
    async def add_event(self, ctx, event_name: str, event_time: str, *, description: str):
        await self.bot.db.execute(
            "INSERT INTO schedule (guild_id, event_name, event_time, description) VALUES (?, ?, ?, ?)",
            (ctx.guild.id, event_name, event_time, description)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Event Added", f"Added **{event_name}** ({event_time}) to the schedule."))

    @schedule_group.command(name="remove", description="Remove an event from the schedule by ID.")
    @commands.has_permissions(administrator=True)
    async def remove_event(self, ctx, event_id: int):
        async with self.bot.db.execute("SELECT event_name FROM schedule WHERE id = ? AND guild_id = ?", (event_id, ctx.guild.id)) as cursor:
            row = await cursor.fetchone()
        if not row:
            await ctx.send("❌ Event ID not found.", ephemeral=True)
            return

        await self.bot.db.execute("DELETE FROM schedule WHERE id = ? AND guild_id = ?", (event_id, ctx.guild.id))
        await self.bot.db.execute("DELETE FROM schedule_subscriptions WHERE event_id = ?", (event_id,))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Event Removed", f"Successfully removed event ID `{event_id}`."))

    @schedule_group.command(name="view", description="View the current stream schedule.")
    async def view_schedule(self, ctx):
        async with self.bot.db.execute("SELECT id, event_name, event_time, description FROM schedule WHERE guild_id = ?", (ctx.guild.id,)) as cursor:
            rows = await cursor.fetchall()

        if not rows:
            await ctx.send(embed=KamEmbeds.info("Schedule Empty", "No events are currently scheduled. Check back later!"))
            return

        embed = discord.Embed(title="📅 KamDaTopic's Stream Schedule", color=KamEmbeds.PURPLE)
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)

        for eid, name, time, desc in rows:
            # Check subscriptions count
            async with self.bot.db.execute("SELECT COUNT(*) FROM schedule_subscriptions WHERE event_id = ?", (eid,)) as c2:
                subs = (await c2.fetchone())[0]
            embed.add_field(
                name=f"🆔 {eid} | {name}",
                value=f"🕒 **Time:** {time}\n📝 **Details:** {desc}\n*Use `/schedule subscribe event_id: {eid}` to get notified!* (🔔 {subs} Subs)",
                inline=False
            )
        embed.set_footer(text="Keep notifications on so you never miss a live stream!")
        await ctx.send(embed=embed)

    @schedule_group.command(name="subscribe", description="Subscribe to stream alerts for a specific scheduled event.")
    async def subscribe_event(self, ctx, event_id: int):
        async with self.bot.db.execute("SELECT event_name FROM schedule WHERE id = ? AND guild_id = ?", (event_id, ctx.guild.id)) as cursor:
            row = await cursor.fetchone()
        if not row:
            await ctx.send("❌ Event ID not found.", ephemeral=True)
            return

        name = row[0]
        try:
            await self.bot.db.execute(
                "INSERT INTO schedule_subscriptions (event_id, user_id) VALUES (?, ?)",
                (event_id, ctx.author.id)
            )
            await self.bot.db.commit()
            await ctx.send(embed=KamEmbeds.success("Subscribed!", f"You will receive a DM alert when **{name}** is triggered or starts!"), ephemeral=True)
        except Exception:
            await ctx.send(f"ℹ️ You are already subscribed to **{name}**.", ephemeral=True)

    @schedule_group.command(name="unsubscribe", description="Unsubscribe from alerts for a scheduled event.")
    async def unsubscribe_event(self, ctx, event_id: int):
        await self.bot.db.execute(
            "DELETE FROM schedule_subscriptions WHERE event_id = ? AND user_id = ?",
            (event_id, ctx.author.id)
        )
        await self.bot.db.commit()
        await ctx.send("✅ You have unsubscribed from alerts for this event.", ephemeral=True)

    @schedule_group.command(name="trigger", description="Alert all subscribed members for an event.")
    @commands.has_permissions(administrator=True)
    async def trigger_event(self, ctx, event_id: int):
        async with self.bot.db.execute("SELECT event_name, event_time, description FROM schedule WHERE id = ? AND guild_id = ?", (event_id, ctx.guild.id)) as cursor:
            row = await cursor.fetchone()
        if not row:
            await ctx.send("❌ Event ID not found.", ephemeral=True)
            return

        name, time, desc = row
        async with self.bot.db.execute("SELECT user_id FROM schedule_subscriptions WHERE event_id = ?", (event_id,)) as cursor:
            users = await cursor.fetchall()

        if not users:
            await ctx.send("ℹ️ No members are subscribed to this event yet.", ephemeral=True)
            return

        await ctx.defer()
        
        embed = discord.Embed(title=f"🚨 Stream Event Alert: {name}", color=KamEmbeds.TEAL)
        embed.description = f"**{name}** is scheduled for **{time}** and is about to start!\n\n**Details:**\n{desc}"
        embed.set_footer(text="You received this because you subscribed to this stream event.")

        alerted = 0
        for uid_row in users:
            uid = uid_row[0]
            member = ctx.guild.get_member(uid)
            if not member:
                try:
                    member = await ctx.guild.fetch_member(uid)
                except Exception:
                    continue
            try:
                await member.send(embed=embed)
                alerted += 1
            except Exception:
                pass

        await ctx.send(embed=KamEmbeds.success("Alert Sent", f"Successfully sent DM alerts to **{alerted}** subscribed members!"))

async def setup(bot):
    await bot.add_cog(Schedule(bot))
