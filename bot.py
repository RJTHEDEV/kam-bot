import discord
from discord.ext import commands
import os
import asyncio
import aiosqlite
from dotenv import load_dotenv
import sys
import traceback
import datetime
import difflib
import subprocess
from utils.embeds import KamEmbeds

load_dotenv()

TOKEN = os.getenv('KAM_BOT_TOKEN') or os.getenv('DISCORD_TOKEN')

# Intents setup
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.voice_states = True
intents.presences = True

class KamBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix='!', intents=intents, help_command=None)
        self.db = None

    async def setup_hook(self):
        # Create directories if they do not exist
        os.makedirs("data", exist_ok=True)
        
        try:
            # Initialize database
            self.db = await aiosqlite.connect('data/kam_bot.db')
            await self.create_tables()
            print("Database tables created/checked.")
            
            # Load cogs
            for filename in os.listdir('./cogs'):
                if filename.endswith('.py') and not filename.startswith('__'):
                    try:
                        await self.load_extension(f'cogs.{filename[:-3]}')
                        print(f'Loaded Cog: {filename}')
                    except Exception as e:
                        print(f"Failed to load Cog {filename}: {e}")
                        traceback.print_exc()
            
            # Sync commands
            try:
                synced = await self.tree.sync()
                print(f"Synced {len(synced)} slash commands globally.")
            except Exception as e:
                print(f"Error syncing slash commands: {e}")

            print(f'Logged in as {self.user} (ID: {self.user.id})')
            
        except Exception as e:
            print(f"Setup Hook Error: {e}")

        # Global tree error handler
        self.tree.on_error = self.on_app_command_error
        
    async def on_command_error(self, ctx, error):
        if isinstance(error, commands.CommandNotFound):
            cmd = ctx.invoked_with
            all_cmds = [c.name for c in self.commands]
            matches = difflib.get_close_matches(cmd, all_cmds, n=1, cutoff=0.6)
            msg = f"Command `!{cmd}` not found."
            if matches:
                msg += f"\nDid you mean `!{matches[0]}`?"
            await ctx.send(embed=KamEmbeds.error("Unknown Command", msg))
            return
        elif isinstance(error, commands.CommandOnCooldown):
            await ctx.send(embed=KamEmbeds.warning("Cooldown", f"Try again <t:{int(datetime.datetime.now().timestamp() + error.retry_after)}:R>."))
            return
        elif isinstance(error, commands.MissingPermissions):
            perms = ", ".join(error.missing_permissions)
            await ctx.send(embed=KamEmbeds.error("Permission Denied", f"You need **{perms}** permissions."))
            return
        elif isinstance(error, commands.BotMissingPermissions):
            perms = ", ".join(error.missing_permissions)
            await ctx.send(embed=KamEmbeds.error("Bot Missing Permissions", f"I need **{perms}** permissions."))
            return
        else:
            await ctx.send(embed=KamEmbeds.error("Error", f"An error occurred: {str(error)}"))
            print(f"Command Error: {error}", file=sys.stderr)
            traceback.print_exception(type(error), error, error.__traceback__, file=sys.stderr)

    async def on_app_command_error(self, interaction: discord.Interaction, error: discord.app_commands.AppCommandError):
        embed = KamEmbeds.error("Application Command Error", f"An error occurred: {str(error)}")
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
        print(f"App Command Error: {error}", file=sys.stderr)

    async def create_tables(self):
        async with self.db.cursor() as cursor:
            # Users Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER,
                    guild_id INTEGER,
                    pledges INTEGER DEFAULT 0,
                    bank INTEGER DEFAULT 0,
                    xp INTEGER DEFAULT 0,
                    level INTEGER DEFAULT 1,
                    last_daily TEXT,
                    last_weekly TEXT,
                    last_work TEXT,
                    daily_streak INTEGER DEFAULT 0,
                    PRIMARY KEY (user_id, guild_id)
                )
            ''')
            
            # YouTube Alerts Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS youtube_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    channel_id INTEGER,
                    youtube_channel_id TEXT,
                    last_video_id TEXT,
                    discord_user_id INTEGER,
                    custom_message TEXT
                )
            ''')
            
            # Twitch Alerts Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS twitch_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    channel_id INTEGER,
                    twitch_username TEXT,
                    is_live INTEGER DEFAULT 0,
                    discord_user_id INTEGER,
                    custom_message TEXT
                )
            ''')

            # Kick Alerts Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS kick_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    channel_id INTEGER,
                    kick_username TEXT,
                    is_live INTEGER DEFAULT 0,
                    discord_user_id INTEGER,
                    custom_message TEXT
                )
            ''')

            # TikTok Alerts Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS tiktok_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    channel_id INTEGER,
                    tiktok_username TEXT,
                    is_live INTEGER DEFAULT 0,
                    last_video_id TEXT,
                    discord_user_id INTEGER,
                    custom_message TEXT
                )
            ''')

            # Live Roles Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS live_roles (
                    guild_id INTEGER PRIMARY KEY,
                    role_id INTEGER
                )
            ''')
            
            # Store Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS store (
                    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    name TEXT,
                    price INTEGER,
                    description TEXT,
                    category TEXT DEFAULT 'Perks',
                    UNIQUE(guild_id, name)
                )
            ''')

            # Inventory Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS inventory (
                    user_id INTEGER,
                    guild_id INTEGER,
                    item_name TEXT,
                    quantity INTEGER,
                    PRIMARY KEY (user_id, guild_id, item_name)
                )
            ''')

            # Clips Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS clips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    submitter_id INTEGER,
                    url TEXT,
                    description TEXT,
                    upvotes INTEGER DEFAULT 0,
                    message_id INTEGER,
                    timestamp TEXT
                )
            ''')

            # Clip Votes Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS clip_votes (
                    clip_id INTEGER,
                    user_id INTEGER,
                    vote_type TEXT,
                    PRIMARY KEY (clip_id, user_id)
                )
            ''')

            # Schedule Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS schedule (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    event_name TEXT,
                    event_time TEXT,
                    description TEXT
                )
            ''')

            # Giveaways Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS giveaways (
                    message_id INTEGER PRIMARY KEY,
                    channel_id INTEGER,
                    guild_id INTEGER,
                    prize TEXT,
                    end_time TEXT,
                    winners_count INTEGER,
                    ended BOOLEAN DEFAULT 0
                )
            ''')

            # Giveaway Entries Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS giveaway_entries (
                    message_id INTEGER,
                    user_id INTEGER,
                    PRIMARY KEY (message_id, user_id)
                )
            ''')

            # Raffles Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS raffles (
                    raffle_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id INTEGER,
                    guild_id INTEGER,
                    message_id INTEGER,
                    prize TEXT,
                    ticket_cost INTEGER,
                    ended BOOLEAN DEFAULT 0
                )
            ''')

            # Raffle Entries Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS raffle_entries (
                    raffle_id INTEGER,
                    user_id INTEGER,
                    entries_count INTEGER,
                    PRIMARY KEY (raffle_id, user_id)
                )
            ''')

            # Ticket Panels Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS ticket_panels (
                    message_id INTEGER PRIMARY KEY,
                    channel_id INTEGER,
                    guild_id INTEGER,
                    title TEXT,
                    description TEXT
                )
            ''')

            # Tickets Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS tickets (
                    channel_id INTEGER PRIMARY KEY,
                    guild_id INTEGER,
                    user_id INTEGER,
                    panel_message_id INTEGER,
                    status TEXT DEFAULT 'open'
                )
            ''')

            # Birthdays Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS birthdays (
                    user_id INTEGER,
                    guild_id INTEGER,
                    month INTEGER,
                    day INTEGER,
                    PRIMARY KEY (user_id, guild_id)
                )
            ''')

            # Warnings Table (Infractions)
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS warnings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    user_id INTEGER,
                    mod_id INTEGER,
                    type TEXT DEFAULT 'Warn',
                    reason TEXT,
                    timestamp TEXT
                )
            ''')

            # Quests Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS quests (
                    user_id INTEGER,
                    guild_id INTEGER,
                    quest_type TEXT,
                    target INTEGER,
                    progress INTEGER DEFAULT 0,
                    completed BOOLEAN DEFAULT 0,
                    date_assigned TEXT,
                    PRIMARY KEY (user_id, guild_id)
                )
            ''')

            # Custom Commands Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS custom_commands (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    trigger TEXT,
                    response TEXT,
                    UNIQUE(guild_id, trigger)
                )
            ''')

            # Starboard Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS starboard (
                    message_id INTEGER PRIMARY KEY,
                    starboard_message_id INTEGER
                )
            ''')

            # Automod Settings Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS automod_settings (
                    guild_id INTEGER PRIMARY KEY,
                    banned_words TEXT DEFAULT '',
                    anti_spam INTEGER DEFAULT 1,
                    anti_caps INTEGER DEFAULT 1,
                    punishment TEXT DEFAULT 'warn'
                )
            ''')

            # Guild Settings Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS guild_settings (
                    guild_id INTEGER PRIMARY KEY,
                    welcome_channel_id INTEGER,
                    log_channel_id INTEGER,
                    auto_role_id INTEGER,
                    live_role_id INTEGER,
                    bot_admin_role_id INTEGER,
                    clips_channel_id INTEGER,
                    level_up_channel_id INTEGER,
                    starboard_channel_id INTEGER,
                    starboard_threshold INTEGER DEFAULT 3,
                    starboard_emoji TEXT DEFAULT '⭐'
                )
            ''')

            # Sticky Roles Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS sticky_roles (
                    guild_id INTEGER,
                    user_id INTEGER,
                    role_ids TEXT,
                    PRIMARY KEY (guild_id, user_id)
                )
            ''')

            # Casino Jackpot Table
            await cursor.execute('''
                CREATE TABLE IF NOT EXISTS casino_jackpot (
                    id INTEGER PRIMARY KEY,
                    amount INTEGER DEFAULT 10000
                )
            ''')
            # Check if jackpot row exists
            await cursor.execute("SELECT COUNT(*) FROM casino_jackpot WHERE id = 1")
            if (await cursor.fetchone())[0] == 0:
                await cursor.execute("INSERT INTO casino_jackpot (id, amount) VALUES (1, 10000)")

        await self.db.commit()

    async def close(self):
        if self.db:
            await self.db.close()
        await super().close()

    async def on_message(self, message):
        if message.author.bot:
            return
        
        # Admin command to sync commands manually
        if message.content == "!sync" and message.author.guild_permissions.administrator:
            try:
                synced = await self.tree.sync()
                self.tree.clear_commands(guild=message.guild)
                await self.tree.sync(guild=message.guild)
                await message.channel.send("✅ Synced global and cleared duplicate guild commands successfully.")
            except Exception as e:
                await message.channel.send(f"Error syncing commands: {e}")
            return

        await self.process_commands(message)

bot = KamBot()

def cleanup_lock():
    if os.path.exists("kam_bot.lock"):
        try:
            os.remove("kam_bot.lock")
        except OSError:
            pass

def check_single_instance():
    lock_file = "kam_bot.lock"
    if os.path.exists(lock_file):
        try:
            with open(lock_file, "r") as f:
                content = f.read().strip()
                if content:
                    pid = int(content)
                    try:
                        if sys.platform == 'win32':
                            cmd = f'tasklist /FI "PID eq {pid}"'
                            output = subprocess.check_output(cmd, creationflags=0x08000000).decode()
                            if str(pid) in output:
                                print(f"Error: KAM Bot is already running (PID: {pid}). Aborting.")
                                sys.exit(1)
                            else:
                                raise OSError("Process not found")
                        else:
                            os.kill(pid, 0)
                            print(f"Error: KAM Bot is already running (PID: {pid}). Aborting.")
                            sys.exit(1)
                    except (OSError, subprocess.CalledProcessError):
                        pass
        except Exception:
            pass
            
    with open(lock_file, "w") as f:
        f.write(str(os.getpid()))

if __name__ == "__main__":
    if not TOKEN:
        print("Error: KAM_BOT_TOKEN not found in environment. Please add it to your .env file.")
        sys.exit(1)
        
    check_single_instance()
    import atexit
    atexit.register(cleanup_lock)
    
    try:
        bot.run(TOKEN)
    except Exception as e:
        print(f"Error starting KAM Bot: {e}")
