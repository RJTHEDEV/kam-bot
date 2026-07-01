import discord
from discord.ext import commands
from utils.embeds import KamEmbeds

ffmpeg_options = {
    'options': '-vn',
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5'
}

DEFAULT_SOUNDS = [
    ("sheesh", "https://www.soundboard.com/mediafiles/mz/Mzg1ODk1ODMzODU4OTgw_yU_2f28b4g2Q.MP3", 50),
    ("bruh", "https://www.myinstants.com/media/sounds/bruh.mp3", 25),
    ("sad", "https://www.myinstants.com/media/sounds/sad-violin.mp3", 40),
    ("airhorn", "https://www.myinstants.com/media/sounds/airhorn.mp3", 30),
    ("rage", "https://www.myinstants.com/media/sounds/keyboard-smash.mp3", 50)
]

class Soundboard(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # Create database table
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS soundboard (
                guild_id INTEGER,
                name TEXT,
                url TEXT,
                cost INTEGER DEFAULT 50,
                PRIMARY KEY (guild_id, name)
            )
        ''')
        await self.bot.db.commit()

    async def ensure_defaults(self, guild_id):
        # Populates default sounds for a guild if they are empty
        async with self.bot.db.execute("SELECT COUNT(*) FROM soundboard WHERE guild_id = ?", (guild_id,)) as cursor:
            row = await cursor.fetchone()
            if row and row[0] == 0:
                for name, url, cost in DEFAULT_SOUNDS:
                    await self.bot.db.execute(
                        "INSERT INTO soundboard (guild_id, name, url, cost) VALUES (?, ?, ?, ?)",
                        (guild_id, name, url, cost)
                    )
                await self.bot.db.commit()

    @commands.hybrid_group(name="soundboard", invoke_without_command=True, description="Play funny sound bites in voice channels.")
    async def soundboard_group(self, ctx):
        await ctx.send("Use `/soundboard play <name>`, `/soundboard list`, or administrator management commands.", ephemeral=True)

    @soundboard_group.command(name="list", description="List all available soundboard sounds and their costs.")
    async def sound_list(self, ctx):
        await self.ensure_defaults(ctx.guild.id)
        
        embed = discord.Embed(title="🎙️ KAMFAM Soundboard", color=KamEmbeds.PURPLE)
        
        desc = ""
        async with self.bot.db.execute("SELECT name, cost, url FROM soundboard WHERE guild_id = ? ORDER BY name ASC", (ctx.guild.id,)) as cursor:
            async for name, cost, url in cursor:
                desc += f"• **`{name}`** — 🪙 {cost} Topics\n"
                
        embed.description = desc or "No sounds available on this server."
        embed.set_footer(text="Play sounds in voice with /soundboard play <name>")
        await ctx.send(embed=embed)

    @soundboard_group.command(name="play", description="Play a sound in your current voice channel.")
    async def play_sound(self, ctx, name: str):
        await self.ensure_defaults(ctx.guild.id)
        
        if not ctx.author.voice:
            await ctx.send(embed=KamEmbeds.error("Voice Error", "You must be in a voice channel to use the soundboard!"), ephemeral=True)
            return

        # Fetch sound from DB
        async with self.bot.db.execute(
            "SELECT url, cost FROM soundboard WHERE guild_id = ? AND name = ?", 
            (ctx.guild.id, name.lower())
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            await ctx.send(embed=KamEmbeds.error("Sound Not Found", f"Sound `{name}` does not exist. Use `/soundboard list` to see options."), ephemeral=True)
            return

        sound_url, cost = row

        # Fetch user balance (using column 'pledges')
        async with self.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (ctx.author.id, ctx.guild.id)) as cursor:
            user_row = await cursor.fetchone()
            
        if not user_row or user_row[0] < cost:
            await ctx.send(embed=KamEmbeds.error("Not Enough Topics", f"You need **{cost} Topics** to play this sound. (Your balance: {user_row[0] if user_row else 0})"), ephemeral=True)
            return

        # Connect or use voice
        voice_channel = ctx.author.voice.channel
        voice_client = ctx.guild.voice_client

        if not voice_client:
            try:
                voice_client = await voice_channel.connect()
            except Exception as e:
                await ctx.send(embed=KamEmbeds.error("Voice Connection Failed", f"Could not connect to voice channel: {e}"), ephemeral=True)
                return
        elif voice_client.channel != voice_channel:
            await voice_client.move_to(voice_channel)

        # Stop current audio if playing
        if voice_client.is_playing() or voice_client.is_paused():
            voice_client.stop()

        # Deduct cost (using column 'pledges')
        await self.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (cost, ctx.author.id, ctx.guild.id))
        await self.bot.db.commit()

        # Play sound
        try:
            source = discord.FFmpegPCMAudio(sound_url, **ffmpeg_options)
            voice_client.play(source, after=lambda e: print(f"Soundboard play error: {e}") if e else None)
            await ctx.send(embed=KamEmbeds.success("Soundboard Played 🔊", f"Played sound bite **`{name}`** for **{cost} Topics**."))
        except Exception as e:
            await ctx.send(embed=KamEmbeds.error("Playback Error", f"An error occurred while attempting to play the sound: {e}"), ephemeral=True)

    @soundboard_group.command(name="add", description="Add a custom sound to the soundboard.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def add_sound(self, ctx, name: str, url: str, cost: int = 50):
        if cost < 0:
            await ctx.send("Cost cannot be negative.", ephemeral=True)
            return
        if not url.endswith((".mp3", ".wav", ".ogg", ".MP3")):
            await ctx.send(embed=KamEmbeds.warning("Link Warning", "Please ensure the URL points to a direct audio file stream (like a .mp3)."), ephemeral=True)

        await self.ensure_defaults(ctx.guild.id)
        
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO soundboard (guild_id, name, url, cost) VALUES (?, ?, ?, ?)",
            (ctx.guild.id, name.lower().strip(), url, cost)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Sound Added", f"Successfully added **`{name.lower()}`** to the soundboard with a cost of {cost} Topics."))

    @soundboard_group.command(name="remove", description="Remove a sound from the soundboard.")
    @discord.app_commands.default_permissions(administrator=True)
    @commands.has_permissions(administrator=True)
    async def remove_sound(self, ctx, name: str):
        await self.ensure_defaults(ctx.guild.id)
        
        async with self.bot.db.execute("SELECT name FROM soundboard WHERE guild_id = ? AND name = ?", (ctx.guild.id, name.lower().strip())) as cursor:
            if not await cursor.fetchone():
                await ctx.send(embed=KamEmbeds.error("Not Found", f"Sound `{name}` does not exist on the soundboard."), ephemeral=True)
                return

        await self.bot.db.execute("DELETE FROM soundboard WHERE guild_id = ? AND name = ?", (ctx.guild.id, name.lower().strip()))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Sound Removed", f"Successfully removed **`{name.lower()}`** from the soundboard."))

async def setup(bot):
    await bot.add_cog(Soundboard(bot))
