import discord
from discord.ext import commands
import sqlite3
from utils.embeds import KamEmbeds

DEFAULT_STORE_ITEMS = [
    # Materials
    ("Metal Scraps", 50, "Raw scrap metal used for crafting controllers and accessories.", "Materials"),
    ("LED Strips", 75, "Bright neon strips to give your custom gear that streamer glow.", "Materials"),
    ("Vibranium Shards", 150, "Extremely rare elements used to craft hero gear.", "Materials"),
    ("Toolkit", 200, "A basic repair and customization toolkit.", "Materials"),
    # Perks
    ("KAMFAM VIP Role", 5000, "Get the exclusive KAMFAM VIP role in the server.", "Perks"),
    ("CoD Legend Role", 3000, "Display the Call of Duty Legend role on your profile.", "Perks"),
    ("DBD Survivor Role", 2500, "Display the Dead by Daylight Survivor role on your profile.", "Perks"),
    ("Marvel Rivals Hero Role", 4000, "Display the Marvel Rivals Hero role on your profile.", "Perks"),
    # Items
    ("Controller Scuf", 1000, "A pro gaming controller that boosts Call of Duty work shift payouts by 30%.", "Items"),
    ("Survivor Flashlight", 750, "A handy flashlight that increases Dead by Daylight loop work success chance.", "Items"),
    ("Vibranium Shield", 1200, "A sleek energy shield that increases Marvel Rivals work success payouts by 25%.", "Items"),
    ("Hacker Rig", 1500, "A setup that boosts all high-risk job outputs.", "Items")
]

CRAFTING_RECIPES = {
    "controller scuf": {
        "mats": {"Metal Scraps": 5, "LED Strips": 2, "Toolkit": 1},
        "desc": "🎮 Crafted Scuf Controller. Increases Call of Duty shift payouts by 30%."
    },
    "survivor flashlight": {
        "mats": {"Metal Scraps": 3, "LED Strips": 3, "Toolkit": 1},
        "desc": "🔦 Crafted Survivor Flashlight. Increases Dead by Daylight shift success rates."
    },
    "vibranium shield": {
        "mats": {"Vibranium Shards": 3, "Metal Scraps": 2, "Toolkit": 1},
        "desc": "🛡️ Crafted Vibranium Shield. Increases Marvel Rivals shift payouts by 25%."
    },
    "hacker rig": {
        "mats": {"Metal Scraps": 5, "LED Strips": 5, "Toolkit": 2},
        "desc": "💻 Crafted Hacker Rig. Boosts high-risk job outputs."
    }
}


class StoreDropdown(discord.ui.Select):
    def __init__(self, items, action_name):
        self.action_name = action_name
        options = [
            discord.SelectOption(
                label=f"{item[2]} ({item[3]} Topics)",
                description=item[4][:100],
                value=item[2]
            ) for item in items
        ]
        super().__init__(placeholder=f"Select an item to {action_name}...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        item_name = self.values[0]
        await self.view.handle_item_selection(interaction, item_name)


class StoreView(discord.ui.View):
    def __init__(self, cog, items, user, action_name="buy"):
        super().__init__(timeout=60)
        self.cog = cog
        self.items = items
        self.user = user
        self.action_name = action_name
        self.add_item(StoreDropdown(items, action_name))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user != self.user:
            await interaction.response.send_message("You can't buy items for someone else!", ephemeral=True)
            return False
        return True

    async def handle_item_selection(self, interaction, item_name):
        for child in self.children:
            child.disabled = True
            
        guild_id = interaction.guild.id
        user_id = self.user.id
        
        # Fetch item details
        async with self.cog.bot.db.execute("SELECT price, category FROM store WHERE guild_id = ? AND name = ?", (guild_id, item_name)) as cursor:
            item_row = await cursor.fetchone()
            
        if not item_row:
            await interaction.response.edit_message(embed=KamEmbeds.error("Error", "Item not found in store."), view=self)
            return
            
        price, category = item_row
        
        # Fetch user balance
        async with self.cog.bot.db.execute("SELECT pledges FROM users WHERE user_id = ? AND guild_id = ?", (user_id, guild_id)) as cursor:
            balance_row = await cursor.fetchone()
            
        balance = balance_row[0] if balance_row else 0
        
        if balance < price:
            await interaction.response.edit_message(embed=KamEmbeds.error("Insufficient Funds", f"You need **{price:,} Topics** to buy **{item_name}** but only have **{balance:,} Topics**."), view=self)
            return
            
        # Perform transactions
        await self.cog.bot.db.execute("UPDATE users SET pledges = pledges - ? WHERE user_id = ? AND guild_id = ?", (price, user_id, guild_id))
        
        # If it's a role/perk
        if category == "Perks":
            # Set up the role if it exists
            role = discord.utils.get(interaction.guild.roles, name=item_name.replace(" Role", ""))
            if role:
                try:
                    await self.user.add_roles(role, reason=f"Purchased from store: {item_name}")
                    role_added = True
                except discord.Forbidden:
                    role_added = False
            else:
                role_added = False
                
            # Log purchase in inventory just in case
            await self.cog.add_to_inventory(user_id, guild_id, item_name, 1)
            
            desc = f"You bought **{item_name}** for **{price:,} Topics**!"
            if role_added:
                desc += f"\nThe role **{role.mention}** has been added to your profile."
            else:
                desc += f"\n*(Note: Role role could not be assigned. Ensure a server role named '{item_name.replace(' Role', '')}' exists and is below the bot's hierarchy)*"
                
            await interaction.response.edit_message(embed=KamEmbeds.success("Purchase Successful!", desc), view=self)
        else:
            # Physical inventory item
            await self.cog.add_to_inventory(user_id, guild_id, item_name, 1)
            await interaction.response.edit_message(embed=KamEmbeds.success("Purchase Successful!", f"You bought **{item_name}** for **{price:,} Topics**!\nIt has been added to your `/inventory`."), view=self)
            
        await self.cog.bot.db.commit()


class Store(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def add_to_inventory(self, user_id, guild_id, item_name, qty):
        async with self.bot.db.execute(
            "SELECT quantity FROM inventory WHERE user_id = ? AND guild_id = ? AND item_name = ?",
            (user_id, guild_id, item_name)
        ) as cursor:
            row = await cursor.fetchone()
            
        if row:
            await self.bot.db.execute(
                "UPDATE inventory SET quantity = quantity + ? WHERE user_id = ? AND guild_id = ? AND item_name = ?",
                (qty, user_id, guild_id, item_name)
            )
        else:
            await self.bot.db.execute(
                "INSERT INTO inventory (user_id, guild_id, item_name, quantity) VALUES (?, ?, ?, ?)",
                (user_id, guild_id, item_name, qty)
            )

    @commands.hybrid_group(name="store", invoke_without_command=True, description="Open the KAMFAM Store.")
    async def store_group(self, ctx):
        # Fetch items
        async with self.bot.db.execute("SELECT item_id, guild_id, name, price, description, category FROM store WHERE guild_id = ? ORDER BY price ASC", (ctx.guild.id,)) as cursor:
            rows = await cursor.fetchall()
            
        if not rows:
            await ctx.send(embed=KamEmbeds.info("Store Empty", "The server store is currently empty. Admins can run `/store populate` to initialize default items."))
            return
            
        embed = discord.Embed(title="🛒 KAMFAM Server Store", description="Spend your hard-earned **Topics** on custom items and server roles!", color=KamEmbeds.PURPLE)
        embed.set_thumbnail(url=ctx.guild.icon.url if ctx.guild.icon else None)
        
        categories = {}
        for r in rows:
            cat = r[5]
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(r)
            
        for cat_name, cat_items in categories.items():
            field_val = ""
            for item in cat_items:
                field_val += f"• **{item[2]}** — {item[3]:,} Topics\n*{item[4]}*\n\n"
            embed.add_field(name=f"📦 {cat_name}", value=field_val, inline=False)
            
        view = StoreView(self, rows, ctx.author, "buy")
        await ctx.send(embed=embed, view=view)

    @store_group.command(name="populate", description="Admin: Populate the store with default items.")
    @commands.has_permissions(administrator=True)
    async def populate_store(self, ctx):
        for item in DEFAULT_STORE_ITEMS:
            try:
                await self.bot.db.execute(
                    "INSERT OR IGNORE INTO store (guild_id, name, price, description, category) VALUES (?, ?, ?, ?, ?)",
                    (ctx.guild.id, item[0], item[1], item[2], item[3])
                )
            except Exception as e:
                print(f"Error seeding item {item[0]}: {e}")
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Store Populated", "The store has been successfully loaded with default gamer perks, roles, and crafting materials."))

    @store_group.command(name="add", description="Admin: Add a custom item to the store.")
    @commands.has_permissions(administrator=True)
    async def add_item(self, ctx, name: str, price: int, description: str, category: str = "Perks"):
        if price <= 0:
            await ctx.send("Price must be greater than zero.", ephemeral=True)
            return
            
        try:
            await self.bot.db.execute(
                "INSERT INTO store (guild_id, name, price, description, category) VALUES (?, ?, ?, ?, ?)",
                (ctx.guild.id, name, price, description, category)
            )
            await self.bot.db.commit()
            await ctx.send(embed=KamEmbeds.success("Item Added", f"Successfully added **{name}** to the store for **{price:,} Topics**."))
        except sqlite3.IntegrityError:
            await ctx.send(embed=KamEmbeds.error("Duplicate Item", f"An item named '{name}' already exists in this server's store."))

    @store_group.command(name="remove", description="Admin: Remove an item from the store.")
    @commands.has_permissions(administrator=True)
    async def remove_item(self, ctx, name: str):
        async with self.bot.db.execute("SELECT 1 FROM store WHERE guild_id = ? AND name = ?", (ctx.guild.id, name)) as cursor:
            row = await cursor.fetchone()
            
        if not row:
            await ctx.send(embed=KamEmbeds.error("Not Found", f"No item named '{name}' found in the store."), ephemeral=True)
            return
            
        await self.bot.db.execute("DELETE FROM store WHERE guild_id = ? AND name = ?", (ctx.guild.id, name))
        await self.bot.db.commit()
        await ctx.send(embed=KamEmbeds.success("Item Removed", f"Successfully removed **{name}** from the server store."))

    @commands.hybrid_command(name="inventory", aliases=["inv"], description="View your inventory.")
    async def inventory(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        if member.bot:
            await ctx.send("Bots do not have inventories.", ephemeral=True)
            return

        async with self.bot.db.execute("SELECT item_name, quantity FROM inventory WHERE user_id = ? AND guild_id = ? AND quantity > 0", (member.id, ctx.guild.id)) as cursor:
            rows = await cursor.fetchall()
            
        embed = discord.Embed(title=f"🎒 Inventory: {member.display_name}", color=KamEmbeds.PURPLE)
        embed.set_thumbnail(url=member.display_avatar.url)
        
        if not rows:
            embed.description = "Your backpack is empty. Buy items from the `/store` or `/craft` some gadgets!"
        else:
            items_list = ""
            for r in rows:
                items_list += f"• **{r[0]}** x{r[1]}\n"
            embed.description = items_list
            
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="craft", description="Craft pro-gaming items and gadgets.")
    async def craft(self, ctx, item_name: str = None):
        if not item_name:
            # Show recipe board
            embed = discord.Embed(title="🔧 KAMFAM Crafting Board", description="Combine raw materials to build powerful pro-gamer gear!", color=KamEmbeds.PURPLE)
            for name, recipe in CRAFTING_RECIPES.items():
                mats_req = ", ".join([f"{qty}x {mat}" for mat, qty in recipe["mats"].items()])
                embed.add_field(name=name.title(), value=f"**Requires:** {mats_req}\n*{recipe['desc']}*", inline=False)
            await ctx.send(embed=embed)
            return

        target_item = item_name.lower().strip()
        if target_item not in CRAFTING_RECIPES:
            await ctx.send(embed=KamEmbeds.error("Invalid Recipe", f"No recipe found for '{item_name}'. Run `/craft` to view valid recipes."), ephemeral=True)
            return

        recipe = CRAFTING_RECIPES[target_item]
        user_id = ctx.author.id
        guild_id = ctx.guild.id
        
        # Check user inventory for materials
        missing_mats = []
        for mat, req_qty in recipe["mats"].items():
            async with self.bot.db.execute(
                "SELECT quantity FROM inventory WHERE user_id = ? AND guild_id = ? AND item_name = ?",
                (user_id, guild_id, mat)
            ) as cursor:
                row = await cursor.fetchone()
            qty = row[0] if row else 0
            if qty < req_qty:
                missing_mats.append(f"{req_qty - qty}x {mat}")

        if missing_mats:
            await ctx.send(embed=KamEmbeds.error(
                "Insufficient Materials",
                f"You do not have enough materials to craft **{item_name.title()}**.\nMissing: {', '.join(missing_mats)}"
            ), ephemeral=True)
            return

        # Deduct materials
        for mat, req_qty in recipe["mats"].items():
            await self.bot.db.execute(
                "UPDATE inventory SET quantity = quantity - ? WHERE user_id = ? AND guild_id = ? AND item_name = ?",
                (req_qty, user_id, guild_id, mat)
            )

        # Add crafted item
        actual_item_name = [i[0] for i in DEFAULT_STORE_ITEMS if i[0].lower() == target_item][0]
        await self.add_to_inventory(user_id, guild_id, actual_item_name, 1)
        await self.bot.db.commit()

        await ctx.send(embed=KamEmbeds.success(
            "Crafting Successful! 🔧",
            f"Successfully crafted **{actual_item_name}**!\nIt has been added to your backpack."
        ))

async def setup(bot):
    await bot.add_cog(Store(bot))
