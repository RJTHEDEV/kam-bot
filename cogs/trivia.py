import discord
from discord.ext import commands
import random
import asyncio
from utils.embeds import KamEmbeds

TRIVIA_QUESTIONS = [
    {"q": "What is the name of Kam's Discord server community?", "a": "kamfam"},
    {"q": "Which horror game features Killers and Survivors that Kam streams?", "a": "dead by daylight"},
    {"q": "What new Marvel superhero team shooter game does Kam stream?", "a": "marvel rivals"},
    {"q": "What Call of Duty battle royale game does Kam play on stream?", "a": "warzone"},
    {"q": "Which killer in Dead by Daylight carries a chainsaw?", "a": "the hillbilly"},
    {"q": "In Marvel Rivals, which hero is known for shooting web shooters?", "a": "spider-man"},
    {"q": "What Call of Duty map did Warzone originally launch on?", "a": "verdansk"},
    {"q": "What is the currency name used in the KAMFAM server?", "a": "topics"}
]

class KamRushView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=30)
        self.bot = bot
        self.claimed = False

    @discord.ui.button(label="Claim Drop 🎁", style=discord.ButtonStyle.success, emoji="🔥", custom_id="claim_kam_rush")
    async def claim_drop(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.claimed:
            await interaction.response.send_message("❌ This drop has already been claimed!", ephemeral=True)
            return

        self.claimed = True
        self.stop()
        
        button.disabled = True
        button.label = "Claimed!"
        await interaction.response.edit_message(view=self)

        reward = random.randint(200, 1000)
        
        await self.bot.db.execute(
            "INSERT INTO users (user_id, guild_id, pledges) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, guild_id) DO UPDATE SET pledges = pledges + ?",
            (interaction.user.id, interaction.guild.id, reward, reward)
        )
        await self.bot.db.commit()

        embed = discord.Embed(
            title="🎁 Loot Claimed!",
            description=f"🎉 {interaction.user.mention} reacted first and claimed the **KAM RUSH Drop**! They received **{reward:,} Topics**!",
            color=KamEmbeds.GREEN
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        await interaction.channel.send(embed=embed)

class Trivia(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.active_trivia = {} # guild_id: trivia_details

    @commands.hybrid_group(name="trivia", invoke_without_command=True, description="Interactive server trivia.")
    async def trivia_group(self, ctx):
        await ctx.send("Use `/trivia start` or answer an active trivia.", ephemeral=True)

    @trivia_group.command(name="start", description="Start a trivia game in the server.")
    @commands.has_permissions(manage_messages=True)
    async def start_trivia(self, ctx, reward: int = 500):
        guild_id = ctx.guild.id
        if guild_id in self.active_trivia:
            await ctx.send("❌ There is already an active trivia session in this server!", ephemeral=True)
            return

        item = random.choice(TRIVIA_QUESTIONS)
        self.active_trivia[guild_id] = {
            "question": item["q"],
            "answer": item["a"].lower(),
            "channel_id": ctx.channel.id,
            "reward": reward
        }

        embed = discord.Embed(title="🧠 Trivia Royale!", description=f"**Question:**\n{item['q']}\n\n💵 **Reward:** {reward:,} Topics", color=KamEmbeds.PURPLE)
        embed.set_footer(text="Type the correct answer in chat to win! (Case insensitive, expires in 30s)")
        await ctx.send(embed=embed)

        await asyncio.sleep(30)
        if guild_id in self.active_trivia and self.active_trivia[guild_id]["question"] == item["q"]:
            del self.active_trivia[guild_id]
            timeout_embed = discord.Embed(title="⏰ Trivia Expired", description=f"Nobody answered in time! The correct answer was **{item['a'].title()}**.", color=KamEmbeds.RED)
            await ctx.send(embed=timeout_embed)

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return

        guild_id = message.guild.id
        if guild_id not in self.active_trivia:
            return

        session = self.active_trivia[guild_id]
        if message.channel.id != session["channel_id"]:
            return

        if message.content.strip().lower() == session["answer"]:
            del self.active_trivia[guild_id]

            reward = session["reward"]
            await self.bot.db.execute(
                "INSERT INTO users (user_id, guild_id, pledges) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id, guild_id) DO UPDATE SET pledges = pledges + ?",
                (message.author.id, guild_id, reward, reward)
            )
            await self.bot.db.commit()

            embed = discord.Embed(
                title="🎉 Trivia Winner!",
                description=f"🏆 {message.author.mention} got the correct answer: **{session['answer'].title()}**!\n\nThey have been awarded **{reward:,} Topics**!",
                color=KamEmbeds.GREEN
            )
            embed.set_thumbnail(url=message.author.display_avatar.url)
            await message.channel.send(embed=embed)

    @commands.hybrid_command(name="kamrush", description="Trigger a random KAM RUSH loot chest drop event.")
    @commands.has_permissions(manage_messages=True)
    async def kam_rush(self, ctx):
        embed = discord.Embed(
            title="🚨 KAM RUSH DROP! 🚨",
            description="A premium KAMFAM loot chest has appeared in the lobby!\n\n**Click the button below instantly to claim it!**",
            color=KamEmbeds.PURPLE
        )
        embed.set_footer(text="Speed is key!")
        view = KamRushView(self.bot)
        await ctx.send(embed=embed, view=view)

async def setup(bot):
    await bot.add_cog(Trivia(bot))
