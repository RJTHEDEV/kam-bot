import discord
from discord.ext import commands
import datetime
from utils.embeds import KamEmbeds

class Polls(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(description="Create a native Discord poll.")
    async def poll(self, ctx, question: str, options: str, duration: str = "24h", allow_multiselect: bool = False):
        """
        Create a native Discord poll.
        Options separated by | (pipe character). E.g., Option 1 | Option 2 | Option 3
        Duration example: 12h, 3d (max 7 days).
        """
        opts = [o.strip() for o in options.split("|") if o.strip()]
        if len(opts) < 2:
            await ctx.send(embed=KamEmbeds.error("Poll Error", "You need to provide at least 2 options separated by '|'."), ephemeral=True)
            return
        if len(opts) > 10:
            await ctx.send(embed=KamEmbeds.error("Poll Error", "Native Discord polls are limited to a maximum of 10 options."), ephemeral=True)
            return

        # Duration parsing
        duration_delta = datetime.timedelta(hours=24) # Default
        if duration:
            try:
                unit = duration[-1].lower()
                val = int(duration[:-1])
                if unit == 'h': 
                    duration_delta = datetime.timedelta(hours=val)
                elif unit == 'd': 
                    duration_delta = datetime.timedelta(days=val)
                else:
                    await ctx.send(embed=KamEmbeds.error("Invalid Duration", "Invalid duration unit. Use 'h' (hours) or 'd' (days). Example: 12h, 3d."), ephemeral=True)
                    return
                
                # Discord limits: Min 1 hour, Max 7 days
                if duration_delta < datetime.timedelta(hours=1): 
                    duration_delta = datetime.timedelta(hours=1)
                if duration_delta > datetime.timedelta(days=7): 
                    duration_delta = datetime.timedelta(days=7)
            except ValueError:
                await ctx.send(embed=KamEmbeds.error("Invalid Duration Format", "Use format like: 24h, 2d."), ephemeral=True)
                return

        try:
            poll = discord.Poll(
                question=question,
                duration=duration_delta,
                multiple=allow_multiselect
            )
            
            for opt in opts:
                poll.add_answer(text=opt)

            await ctx.send(poll=poll)
        except Exception as e:
            await ctx.send(embed=KamEmbeds.error("Poll Creation Failed", f"An error occurred while creating the poll: {e}"), ephemeral=True)

    @commands.hybrid_command(description="End an active poll early.")
    @discord.app_commands.default_permissions(manage_messages=True)
    @commands.has_permissions(manage_messages=True)
    async def endpoll(self, ctx, message_id: str):
        try:
            mid = int(message_id)
            msg = await ctx.channel.fetch_message(mid)
            if msg.poll:
                await msg.end_poll()
                await ctx.send(embed=KamEmbeds.success("Poll Ended", "The poll has been ended early successfully."))
            else:
                await ctx.send(embed=KamEmbeds.error("Not a Poll", "That message ID does not contain a poll."), ephemeral=True)
        except discord.NotFound:
            await ctx.send(embed=KamEmbeds.error("Not Found", "Poll message not found in this channel."), ephemeral=True)
        except discord.Forbidden:
            await ctx.send(embed=KamEmbeds.error("Forbidden", "I don't have permissions to end polls in this channel."), ephemeral=True)
        except ValueError:
            await ctx.send(embed=KamEmbeds.error("Invalid ID", "Please provide a valid numeric message ID."), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=KamEmbeds.error("Error", f"Failed to end poll: {e}"), ephemeral=True)

async def setup(bot):
    await bot.add_cog(Polls(bot))
