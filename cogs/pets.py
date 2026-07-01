import discord
from discord.ext import commands
import sqlite3
import random
import datetime
from utils.embeds import KamEmbeds

PET_TYPES = {
    "wolf": {
        "cost": 1500,
        "emoji": "🐺",
        "description": "A loyal wolf companion. Provides a work payout multiplier.",
        "multiplier_base": 0.05,
        "multiplier_per_lvl": 0.02
    },
    "tiger": {
        "cost": 2500,
        "emoji": "🐯",
        "description": "A fierce tiger. Boosts daily claim payouts.",
        "multiplier_base": 0.08,
        "multiplier_per_lvl": 0.03
    },
    "owl": {
        "cost": 1200,
        "emoji": "🦉",
        "description": "A wise owl. Increases experience gained in chat.",
        "multiplier_base": 0.04,
        "multiplier_per_lvl": 0.015
    },
    "dragon": {
        "cost": 5000,
        "emoji": "🐉",
        "description": "A legendary dragon. Boosts all work and daily earnings.",
        "multiplier_base": 0.15,
        "multiplier_per_lvl": 0.05
    }
}

PET_FOODS = {
    "kibble": {"cost": 40, "energy": 20, "desc": "Standard pet kibble. (+20 Energy)"},
    "steak": {"cost": 120, "energy": 60, "desc": "Premium juicy steak. (+60 Energy)"},
    "elixir": {"cost": 300, "energy": 100, "desc": "Glowing energy elixir. (+100 Energy, increases XP by 100)"}
}


class PetDropdown(discord.ui.Select):
    def __init__(self, user, action):
        self.action = action
        options = []
        if action == "buy":
            for name, details in PET_TYPES.items():
                options.append(discord.SelectOption(
                    label=f"{details['emoji']} {name.title()}",
                    description=f"{details['cost']} Topics - {details['description']}",
                    value=name
                ))
        elif action == "feed":
            for name, details in PET_FOODS.items():
                options.append(discord.SelectOption(
                    label=name.title(),
                    description=f"{details['cost']} Topics - {details['desc']}",
                    value=name
                ))
        super().__init__(placeholder=f"Choose a pet option to {action}...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        await self.view.handle_selection(interaction, self.values[0])


class PetView(discord.ui.View):
    def __init__(self, cog, user, action="buy"):
        super().__init__(timeout=60)
        self.cog = cog
        self.user = user
        self.action = action
        self.add_item(PetDropdown(user, action))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user != self.user:
            await interaction.response.send_message("This isn't your pet shop menu!", ephemeral=True)
            return False
        return True

    async def handle_selection(self, interaction, selection):
        for child in self.children:
            child.disabled = True
            
        guild_id = interaction.guild.id
        user_id = self.user.id
        
        if self.action == "buy":
            details = PET_TYPES[selection]
            cost = details["cost"]
            
            # Fetch balance
            async with self.cog.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (user_id, guild_id)) as cursor:
                row = await cursor.fetchone()
            bal = row[0] if row else 0
            
            if bal < cost:
                await interaction.response.edit_message(embed=KamEmbeds.error("Insufficient Funds", f"You need **{cost} Topics** to buy this pet."), view=self)
                return
                
            # Check if user already has a pet
            async with self.cog.bot.db.execute("SELECT 1 FROM user_pets WHERE user_id = ? AND guild_id = ?", (user_id, guild_id)) as cursor:
                has_pet = await cursor.fetchone()
                
            if has_pet:
                await interaction.response.edit_message(embed=KamEmbeds.error("Already Adopted", "You already have an active pet. Run `/pet release` before adopting a new companion."), view=self)
                return
                
            # Deduct balance and insert pet
            await self.cog.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (cost, user_id, guild_id))
            await self.cog.bot.db.execute(
                "INSERT INTO user_pets (user_id, guild_id, pet_type, pet_name, level, xp, energy, last_interact) VALUES (?, ?, ?, ?, 1, 0, 100, ?)",
                (user_id, guild_id, selection, f"My {selection.title()}", datetime.datetime.utcnow().isoformat())
            )
            await self.cog.bot.db.commit()
            
            await interaction.response.edit_message(embed=KamEmbeds.success(
                "Pet Adopted! 🎉",
                f"Congratulations! You adopted a **{selection.title()}** for **{cost} Topics**!\nGive it a name using `/pet rename <name>`."
            ), view=self)
            
        elif self.action == "feed":
            food_details = PET_FOODS[selection]
            cost = food_details["cost"]
            
            # Fetch balance
            async with self.cog.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (user_id, guild_id)) as cursor:
                row = await cursor.fetchone()
            bal = row[0] if row else 0
            
            if bal < cost:
                await interaction.response.edit_message(embed=KamEmbeds.error("Insufficient Funds", f"You need **{cost} Topics** to buy this food."), view=self)
                return
                
            # Fetch pet details
            async with self.cog.bot.db.execute("SELECT pet_name, energy, level, xp FROM user_pets WHERE user_id = ? AND guild_id = ?", (user_id, guild_id)) as cursor:
                pet_row = await cursor.fetchone()
                
            if not pet_row:
                await interaction.response.edit_message(embed=KamEmbeds.error("No Pet Companion", "You do not have a pet to feed. Visit `/pet shop` to adopt one!"), view=self)
                return
                
            pet_name, energy, level, xp = pet_row
            new_energy = min(100, energy + food_details["energy"])
            xp_gain = 100 if selection == "elixir" else 15
            new_xp = xp + xp_gain
            
            # Check Level Up
            lvl_up = False
            req_xp = level * 200
            if new_xp >= req_xp:
                new_xp -= req_xp
                level += 1
                lvl_up = True
                
            # Update database
            await self.cog.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (cost, user_id, guild_id))
            await self.cog.bot.db.execute(
                "UPDATE user_pets SET energy = ?, xp = ?, level = ? WHERE user_id = ? AND guild_id = ?",
                (new_energy, new_xp, level, user_id, guild_id)
            )
            await self.cog.bot.db.commit()
            
            desc = f"You fed **{pet_name}** some **{selection.title()}** for **{cost} Topics**!\n• Energy: {energy}% ➡️ {new_energy}%\n• XP: +{xp_gain} gained."
            if lvl_up:
                desc += f"\n\n📈 **LEVEL UP!** {pet_name} leveled up to **Level {level}**!"
                
            await interaction.response.edit_message(embed=KamEmbeds.success("Yum! 🍖", desc), view=self)


class Pets(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        # Create user_pets table if it doesn't exist
        await self.bot.db.execute('''
            CREATE TABLE IF NOT EXISTS user_pets (
                user_id INTEGER,
                guild_id INTEGER,
                pet_type TEXT,
                pet_name TEXT,
                level INTEGER DEFAULT 1,
                xp INTEGER DEFAULT 0,
                energy INTEGER DEFAULT 100,
                last_interact TEXT,
                PRIMARY KEY (user_id, guild_id)
            )
        ''')
        await self.bot.db.commit()

    @commands.hybrid_group(name="pet", invoke_without_command=True, description="Interact with your pet companion.")
    async def pet_group(self, ctx):
        # Fetch pet
        async with self.bot.db.execute(
            "SELECT pet_type, pet_name, level, xp, energy, last_interact FROM user_pets WHERE user_id = ? AND guild_id = ?",
            (ctx.author.id, ctx.guild.id)
        ) as cursor:
            row = await cursor.fetchone()
            
        if not row:
            await ctx.send(embed=KamEmbeds.info("No Pet Companion", "You do not have an active pet. Run `/pet shop` to adopt a companion!"))
            return
            
        pet_type, pet_name, level, xp, energy, last_interact = row
        details = PET_TYPES[pet_type]
        
        embed = discord.Embed(title=f"🐾 {pet_name}", description=f"Type: **{pet_type.title()}** {details['emoji']}\n*{details['description']}*", color=KamEmbeds.PURPLE)
        embed.set_thumbnail(url=ctx.author.display_avatar.url)
        embed.add_field(name="Level 📈", value=f"Level {level}", inline=True)
        embed.add_field(name="XP 🎖️", value=f"{xp}/{level*200}", inline=True)
        embed.add_field(name="Energy ⚡", value=f"{energy}/100", inline=True)
        
        mult = details["multiplier_base"] + (level * details["multiplier_per_lvl"])
        embed.add_field(name="Payout Bonus 💰", value=f"+{mult:.1%} multiplier", inline=False)
        
        await ctx.send(embed=embed)

    @pet_group.command(name="shop", description="Open the pet companion shop.")
    async def pet_shop(self, ctx):
        embed = discord.Embed(title="🐾 Pet Adoption Center", description="Adopt a gaming companion. Pets provide payout multipliers for your work shifts!", color=KamEmbeds.PURPLE)
        for name, details in PET_TYPES.items():
            embed.add_field(name=f"{details['emoji']} {name.title()}", value=f"**Cost:** {details['cost']} Topics\n*{details['description']}*", inline=False)
        view = PetView(self, ctx.author, "buy")
        await ctx.send(embed=embed, view=view)

    @pet_group.command(name="feed", description="Feed your pet companion to restore energy.")
    async def pet_feed(self, ctx):
        embed = discord.Embed(title="🍖 Feed Companion", description="Purchase food to restore your pet's energy. Happy pets keep their payout multipliers active!", color=KamEmbeds.PURPLE)
        for name, details in PET_FOODS.items():
            embed.add_field(name=name.title(), value=f"**Cost:** {details['cost']} Topics\n*{details['desc']}*", inline=False)
        view = PetView(self, ctx.author, "feed")
        await ctx.send(embed=embed, view=view)

    @pet_group.command(name="rename", description="Rename your pet companion.")
    async def pet_rename(self, ctx, name: str):
        async with self.bot.db.execute("SELECT 1 FROM user_pets WHERE user_id = ? AND guild_id = ?", (ctx.author.id, ctx.guild.id)) as cursor:
            row = await cursor.fetchone()
        if not row:
            await ctx.send("You don't have a pet companion to rename.", ephemeral=True)
            return

        if len(name) > 32:
            await ctx.send("Pet name is too long (maximum 32 characters).", ephemeral=True)
            return

        await self.bot.db.execute(
            "UPDATE user_pets SET pet_name = ? WHERE user_id = ? AND guild_id = ?",
            (name, ctx.author.id, ctx.guild.id)
        )
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Pet Renamed", f"Your pet has been renamed to **{name}**!"))

    @pet_group.command(name="release", description="Release your companion back into the wild.")
    async def pet_release(self, ctx):
        async with self.bot.db.execute("SELECT pet_name FROM user_pets WHERE user_id = ? AND guild_id = ?", (ctx.author.id, ctx.guild.id)) as cursor:
            row = await cursor.fetchone()
        if not row:
            await ctx.send("You don't have a pet companion to release.", ephemeral=True)
            return

        pet_name = row[0]
        await self.bot.db.execute("DELETE FROM user_pets WHERE user_id = ? AND guild_id = ?", (ctx.author.id, ctx.guild.id))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Companion Released", f"You released **{pet_name}** back into the wild. Take care, buddy!"))

async def setup(bot):
    await bot.add_cog(Pets(bot))
