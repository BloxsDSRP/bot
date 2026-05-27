# bot.py
import os
import json
import asyncio
import discord
from discord.ext import commands
from discord import app_commands
from typing import Optional

# -------------------------
# CONFIG LOADING
# -------------------------
with open("config.json", "r") as f:
    config = json.load(f)

# Prefer environment variable `DISCORD_TOKEN` for secrets (safer for deployments).
TOKEN = os.getenv("DISCORD_TOKEN") or config.get("token", "")
BOT_OWNER_ID = int(config.get("owner_id", 0))
PREFIX = config.get("prefix", "!")

# -------------------------
# INTENTS & BOT SETUP
# -------------------------
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix=PREFIX, intents=intents)
tree = bot.tree

# -------------------------
# SAFE JSON SAVE/LOAD
# -------------------------
def save_data(filename: str, data):
    temp = filename + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
    os.replace(temp, filename)

def load_data(filename: str, default):
    try:
        with open(filename, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(default, set):
                return set(data)
            return data
    except (FileNotFoundError, json.JSONDecodeError):
        safe_value = list(default) if isinstance(default, set) else default
        save_data(filename, safe_value)
        return default

# -------------------------
# DATA FILES (crash-proof)
# -------------------------
linked_accounts = load_data("linked_accounts.json", {})        # {user_id: roblox_name}
whitelist = load_data("whitelist.json", [])                   # list -> convert to set
whitelist = set(whitelist)
warnings = load_data("warnings.json", {})                     # {user_id: [reasons]}
blacklist = load_data("blacklist.json", {})                   # {user_id: reason}
chat_logs = load_data("chat_logs.json", [])                   # list of messages
command_logs = load_data("command_logs.json", [])             # list of commands
admin_logs = load_data("admin_logs.json", [])                 # admin actions

def add_admin_log(entry: str):
    admin_logs.append(entry)
    save_data("admin_logs.json", admin_logs)

# -------------------------
# UTILITIES
# -------------------------
def is_owner(user: discord.abc.User) -> bool:
    return user.id == BOT_OWNER_ID

def is_guild_owner_or_bot_owner(ctx: commands.Context) -> bool:
    try:
        return ctx.author.id == BOT_OWNER_ID or (ctx.guild and ctx.author.id == ctx.guild.owner_id)
    except Exception:
        return ctx.author.id == BOT_OWNER_ID

def check_guild_owner_or_bot_owner(interaction: discord.Interaction) -> bool:
    try:
        return interaction.user.id == BOT_OWNER_ID or (interaction.guild and interaction.user.id == interaction.guild.owner_id)
    except Exception:
        return interaction.user.id == BOT_OWNER_ID

# -------------------------
# EVENTS: READY, MESSAGE, COMMAND
# -------------------------
@bot.event
async def on_ready():
    # Sync slash commands (global). If you prefer guild-only, use tree.sync(guild=discord.Object(id=GUILD_ID))
    try:
        await tree.sync()
    except Exception:
        pass
    print(f"{bot.user} is online. Owner ID: {BOT_OWNER_ID}")

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    # Log chat
    chat_logs.append({
        "user": str(message.author),
        "user_id": message.author.id,
        "content": message.content,
        "channel": getattr(message.channel, "id", None),
        "timestamp": message.created_at.isoformat()
    })
    save_data("chat_logs.json", chat_logs)

    await bot.process_commands(message)

@bot.event
async def on_command(ctx: commands.Context):
    command_logs.append({
        "user": str(ctx.author),
        "user_id": ctx.author.id,
        "command": ctx.command.name if ctx.command else None,
        "message": ctx.message.content,
        "channel": getattr(ctx.channel, "id", None),
        "timestamp": ctx.message.created_at.isoformat()
    })
    save_data("command_logs.json", command_logs)

# -------------------------
# PREFIX + SLASH: LINK
# -------------------------
@bot.command(name="link")
async def link_prefix(ctx: commands.Context, roblox_username: str):
    linked_accounts[str(ctx.author.id)] = roblox_username
    save_data("linked_accounts.json", linked_accounts)
    await ctx.send(f"{ctx.author.mention} linked to Roblox user **{roblox_username}**")

@tree.command(name="link", description="Link your Roblox username")
@app_commands.describe(roblox_username="Your Roblox username")
async def link_slash(interaction: discord.Interaction, roblox_username: str):
    linked_accounts[str(interaction.user.id)] = roblox_username
    save_data("linked_accounts.json", linked_accounts)
    await interaction.response.send_message(f"{interaction.user.mention} linked to Roblox user **{roblox_username}**", ephemeral=True)

# -------------------------
# PREFIX + SLASH: WHITELIST / UNWHITELIST
# -------------------------
@bot.command(name="whitelist")
@commands.has_permissions(administrator=True)
async def whitelist_prefix(ctx: commands.Context, member: discord.Member):
    if str(member.id) not in linked_accounts:
        return await ctx.send("User must link their Roblox account first.")
    whitelist.add(member.id)
    save_data("whitelist.json", list(whitelist))
    roblox_name = linked_accounts[str(member.id)]
    add_admin_log(f"{ctx.author} whitelisted {roblox_name} ({member.id})")
    await ctx.send(f"✅ **{roblox_name}** has been whitelisted!")

@tree.command(name="whitelist", description="Whitelist a linked user")
@app_commands.describe(member="Member to whitelist")
@app_commands.checks.has_permissions(administrator=True)
async def whitelist_slash(interaction: discord.Interaction, member: discord.Member):
    if str(member.id) not in linked_accounts:
        return await interaction.response.send_message("User must link their Roblox account first.", ephemeral=True)
    whitelist.add(member.id)
    save_data("whitelist.json", list(whitelist))
    roblox_name = linked_accounts[str(member.id)]
    add_admin_log(f"{interaction.user} whitelisted {roblox_name} ({member.id})")
    await interaction.response.send_message(f"✅ **{roblox_name}** has been whitelisted!", ephemeral=False)

@bot.command(name="unwhitelist")
@commands.has_permissions(administrator=True)
async def unwhitelist_prefix(ctx: commands.Context, member: discord.Member):
    if member.id in whitelist:
        whitelist.remove(member.id)
        save_data("whitelist.json", list(whitelist))
        add_admin_log(f"{ctx.author} removed whitelist from {member} ({member.id})")
        await ctx.send(f"❌ {member.mention} removed from whitelist.")
    else:
        await ctx.send("User is not whitelisted.")

@tree.command(name="unwhitelist", description="Remove a user from whitelist")
@app_commands.describe(member="Member to remove from whitelist")
@app_commands.checks.has_permissions(administrator=True)
async def unwhitelist_slash(interaction: discord.Interaction, member: discord.Member):
    if member.id in whitelist:
        whitelist.remove(member.id)
        save_data("whitelist.json", list(whitelist))
        add_admin_log(f"{interaction.user} removed whitelist from {member} ({member.id})")
        await interaction.response.send_message(f"❌ {member.mention} removed from whitelist.", ephemeral=False)
    else:
        await interaction.response.send_message("User is not whitelisted.", ephemeral=True)

# -------------------------
# PREFIX + SLASH: BLACKLIST / UNBLACKLIST / CHECK
# -------------------------
@bot.command(name="blacklist")
@commands.has_permissions(administrator=True)
async def blacklist_prefix(ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided"):
    blacklist[str(member.id)] = reason
    save_data("blacklist.json", blacklist)
    add_admin_log(f"{ctx.author} blacklisted {member} ({member.id}) for: {reason}")
    try:
        await member.send(f"⛔ You were blacklisted.\nReason: **{reason}**")
    except Exception:
        pass
    await ctx.send(f"⛔ {member.mention} blacklisted.\nReason: **{reason}**")

@tree.command(name="blacklist", description="Blacklist a user")
@app_commands.describe(member="Member to blacklist", reason="Reason for blacklist")
@app_commands.checks.has_permissions(administrator=True)
async def blacklist_slash(interaction: discord.Interaction, member: discord.Member, reason: Optional[str] = "No reason provided"):
    blacklist[str(member.id)] = reason
    save_data("blacklist.json", blacklist)
    add_admin_log(f"{interaction.user} blacklisted {member} ({member.id}) for: {reason}")
    try:
        await member.send(f"⛔ You were blacklisted.\nReason: **{reason}**")
    except Exception:
        pass
    await interaction.response.send_message(f"⛔ {member.mention} blacklisted.\nReason: **{reason}**", ephemeral=False)

@bot.command(name="unblacklist")
@commands.has_permissions(administrator=True)
async def unblacklist_prefix(ctx: commands.Context, member: discord.Member):
    if str(member.id) not in blacklist:
        return await ctx.send("User is not blacklisted.")
    del blacklist[str(member.id)]
    save_data("blacklist.json", blacklist)
    add_admin_log(f"{ctx.author} unblacklisted {member} ({member.id})")
    await ctx.send(f"✔️ {member.mention} removed from blacklist.")

@tree.command(name="unblacklist", description="Remove a user from blacklist")
@app_commands.describe(member="Member to remove from blacklist")
@app_commands.checks.has_permissions(administrator=True)
async def unblacklist_slash(interaction: discord.Interaction, member: discord.Member):
    if str(member.id) not in blacklist:
        return await interaction.response.send_message("User is not blacklisted.", ephemeral=True)
    del blacklist[str(member.id)]
    save_data("blacklist.json", blacklist)
    add_admin_log(f"{interaction.user} unblacklisted {member} ({member.id})")
    await interaction.response.send_message(f"✔️ {member.mention} removed from blacklist.", ephemeral=False)

@bot.command(name="blacklistcheck")
async def blacklistcheck_prefix(ctx: commands.Context, member: discord.Member):
    if str(member.id) not in blacklist:
        return await ctx.send(f"{member.mention} is **not** blacklisted.")
    reason = blacklist[str(member.id)]
    await ctx.send(f"⛔ {member.mention} is blacklisted.\nReason: **{reason}**")

@tree.command(name="blacklistcheck", description="Check if a user is blacklisted")
@app_commands.describe(member="Member to check")
async def blacklistcheck_slash(interaction: discord.Interaction, member: discord.Member):
    if str(member.id) not in blacklist:
        return await interaction.response.send_message(f"{member.mention} is **not** blacklisted.", ephemeral=True)
    reason = blacklist[str(member.id)]
    await interaction.response.send_message(f"⛔ {member.mention} is blacklisted.\nReason: **{reason}**", ephemeral=False)

# -------------------------
# PREFIX + SLASH: WARN / WARNINGS
# -------------------------
@bot.command(name="warn")
@commands.has_permissions(administrator=True)
async def warn_prefix(ctx: commands.Context, member: discord.Member, *, reason: str):
    warnings.setdefault(str(member.id), []).append(reason)
    save_data("warnings.json", warnings)
    add_admin_log(f"{ctx.author} warned {member} ({member.id}): {reason}")
    await ctx.send(f"⚠️ {member.mention} warned: **{reason}**")

@tree.command(name="warn", description="Warn a user")
@app_commands.describe(member="Member to warn", reason="Reason for warning")
@app_commands.checks.has_permissions(administrator=True)
async def warn_slash(interaction: discord.Interaction, member: discord.Member, reason: str):
    warnings.setdefault(str(member.id), []).append(reason)
    save_data("warnings.json", warnings)
    add_admin_log(f"{interaction.user} warned {member} ({member.id}): {reason}")
    await interaction.response.send_message(f"⚠️ {member.mention} warned: **{reason}**", ephemeral=False)

@bot.command(name="warnings")
async def warnings_prefix(ctx: commands.Context, member: discord.Member):
    if str(member.id) not in warnings:
        return await ctx.send("This user has no warnings.")
    embed = discord.Embed(title=f"Warnings for {member.display_name}", color=discord.Color.orange())
    for i, reason in enumerate(warnings[str(member.id)], start=1):
        embed.add_field(name=f"Warning {i}", value=reason, inline=False)
    await ctx.send(embed=embed)

@tree.command(name="warnings", description="View warnings for a user")
@app_commands.describe(member="Member to view warnings for")
async def warnings_slash(interaction: discord.Interaction, member: discord.Member):
    if str(member.id) not in warnings:
        return await interaction.response.send_message("This user has no warnings.", ephemeral=True)
    embed = discord.Embed(title=f"Warnings for {member.display_name}", color=discord.Color.orange())
    for i, reason in enumerate(warnings[str(member.id)], start=1):
        embed.add_field(name=f"Warning {i}", value=reason, inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=False)

# -------------------------
# PREFIX + SLASH: ANNOUNCE
# -------------------------
@bot.command(name="announce")
@commands.has_permissions(administrator=True)
async def announce_prefix(ctx: commands.Context, *, message: str):
    add_admin_log(f"{ctx.author} announced: {message}")
    await ctx.send(f"📢 **Announcement:** {message}")

@tree.command(name="announce", description="Send an announcement")
@app_commands.describe(message="Announcement message")
@app_commands.checks.has_permissions(administrator=True)
async def announce_slash(interaction: discord.Interaction, message: str):
    add_admin_log(f"{interaction.user} announced: {message}")
    await interaction.response.send_message(f"📢 **Announcement:** {message}", ephemeral=False)

# -------------------------
# PREFIX + SLASH: SAY (admin)
# -------------------------
@bot.command(name="say")
@commands.has_permissions(administrator=True)
async def say_prefix(ctx: commands.Context, *, message: str):
    try:
        await ctx.message.delete()
    except Exception:
        pass
    await ctx.send(message)

@tree.command(name="say", description="Bot repeats a message (admin only)")
@app_commands.describe(message="Message for the bot to say")
@app_commands.checks.has_permissions(administrator=True)
async def say_slash(interaction: discord.Interaction, message: str):
    await interaction.response.send_message(message)

# -------------------------
# PREFIX + SLASH: VIEWLOGS (admin)
# -------------------------
def format_log_entry(entry):
    user = entry.get("user", "Unknown")
    uid = entry.get("user_id", "")
    content = entry.get("command", entry.get("content", "No content"))
    ts = entry.get("timestamp", "")
    return f"{user} ({uid}) — {content} — {ts}"

@bot.command(name="viewlogs")
@commands.has_permissions(administrator=True)
async def viewlogs_prefix(ctx: commands.Context, log_type: str = "commands"):
    if log_type == "commands":
        logs_to_show = command_logs[-20:]
        title = "📜 Last 20 Command Logs"
    elif log_type == "chat":
        logs_to_show = chat_logs[-20:]
        title = "💬 Last 20 Chat Logs"
    else:
        return await ctx.send("Use: `!viewlogs commands` or `!viewlogs chat`")

    embed = discord.Embed(title=title, color=discord.Color.blue())
    for entry in logs_to_show:
        embed.add_field(name=entry.get("user", "Unknown"), value=entry.get("command", entry.get("content", "No content")), inline=False)
    await ctx.send(embed=embed)

@tree.command(name="viewlogs", description="View recent logs (commands or chat)")
@app_commands.describe(log_type="commands or chat")
@app_commands.checks.has_permissions(administrator=True)
async def viewlogs_slash(interaction: discord.Interaction, log_type: str = "commands"):
    if log_type == "commands":
        logs_to_show = command_logs[-20:]
        title = "📜 Last 20 Command Logs"
    elif log_type == "chat":
        logs_to_show = chat_logs[-20:]
        title = "💬 Last 20 Chat Logs"
    else:
        return await interaction.response.send_message("Use: /viewlogs commands or /viewlogs chat", ephemeral=True)

    embed = discord.Embed(title=title, color=discord.Color.blue())
    for entry in logs_to_show:
        embed.add_field(name=entry.get("user", "Unknown"), value=entry.get("command", entry.get("content", "No content")), inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=False)

# -------------------------
# PREFIX + SLASH: ADMIN PANEL (info)
# -------------------------
@bot.command(name="adminpanel")
@commands.has_permissions(administrator=True)
async def adminpanel_prefix(ctx: commands.Context):
    embed = discord.Embed(title="🛠 Admin Panel", color=discord.Color.gold())
    embed.add_field(name=f"{PREFIX}whitelist @user", value="Whitelist a player", inline=False)
    embed.add_field(name=f"{PREFIX}unwhitelist @user", value="Remove whitelist", inline=False)
    embed.add_field(name=f"{PREFIX}blacklist @user <reason>", value="Blacklist a user", inline=False)
    embed.add_field(name=f"{PREFIX}unblacklist @user", value="Remove blacklist", inline=False)
    embed.add_field(name=f"{PREFIX}blacklistcheck @user", value="Check blacklist", inline=False)
    embed.add_field(name=f"{PREFIX}warn @user <reason>", value="Warn a player", inline=False)
    embed.add_field(name=f"{PREFIX}warnings @user", value="View warnings", inline=False)
    embed.add_field(name=f"{PREFIX}announce <message>", value="Send announcement", inline=False)
    embed.add_field(name=f"{PREFIX}viewlogs <chat/commands>", value="View logs", inline=False)
    embed.add_field(name=f"{PREFIX}say <message>", value="Bot repeats message", inline=False)
    embed.add_field(name=f"{PREFIX}restart", value="Restart bot", inline=False)
    embed.add_field(name=f"{PREFIX}shutdown", value="Shutdown bot", inline=False)
    await ctx.send(embed=embed)

@tree.command(name="adminpanel", description="Show admin panel info")
@app_commands.checks.has_permissions(administrator=True)
async def adminpanel_slash(interaction: discord.Interaction):
    embed = discord.Embed(title="🛠 Admin Panel", color=discord.Color.gold())
    embed.add_field(name="/whitelist @user", value="Whitelist a player", inline=False)
    embed.add_field(name="/unwhitelist @user", value="Remove whitelist", inline=False)
    embed.add_field(name="/blacklist @user <reason>", value="Blacklist a user", inline=False)
    embed.add_field(name="/unblacklist @user", value="Remove blacklist", inline=False)
    embed.add_field(name="/blacklistcheck @user", value="Check blacklist", inline=False)
    embed.add_field(name="/warn @user <reason>", value="Warn a player", inline=False)
    embed.add_field(name="/warnings @user", value="View warnings", inline=False)
    embed.add_field(name="/announce <message>", value="Send announcement", inline=False)
    embed.add_field(name="/viewlogs <chat/commands>", value="View logs", inline=False)
    embed.add_field(name="/say <message>", value="Bot repeats message", inline=False)
    embed.add_field(name="/restart", value="Restart bot", inline=False)
    embed.add_field(name="/shutdown", value="Shutdown bot", inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)

# -------------------------
# PREFIX + SLASH: RESTART / SHUTDOWN
# -------------------------
@bot.command(name="restart")
async def restart_prefix(ctx: commands.Context):
    if not is_guild_owner_or_bot_owner(ctx):
        return await ctx.send("Only the server owner or bot owner can restart the bot.")
    await ctx.send("🔄 Restarting bot...")
    add_admin_log(f"{ctx.author} restarted the bot")
    # Create a restart flag file so external process manager can restart if desired
    with open("restart.flag", "w") as f:
        f.write("restart")
    await bot.close()

@tree.command(name="restart", description="Restart the bot (owner or guild owner)")
@app_commands.check(lambda i: check_guild_owner_or_bot_owner(i))
async def restart_slash(interaction: discord.Interaction):
    await interaction.response.send_message("🔄 Restarting bot...", ephemeral=False)
    add_admin_log(f"{interaction.user} restarted the bot")
    with open("restart.flag", "w") as f:
        f.write("restart")
    await bot.close()

@bot.command(name="shutdown")
async def shutdown_prefix(ctx: commands.Context):
    if not is_guild_owner_or_bot_owner(ctx):
        return await ctx.send("Only the server owner or bot owner can shut down the bot.")
    add_admin_log(f"{ctx.author} shut down the bot")
    await ctx.send("🛑 Bot shutting down...")
    await bot.close()

@tree.command(name="shutdown", description="Shutdown the bot (owner or guild owner)")
@app_commands.check(lambda i: check_guild_owner_or_bot_owner(i))
async def shutdown_slash(interaction: discord.Interaction):
    add_admin_log(f"{interaction.user} shut down the bot")
    await interaction.response.send_message("🛑 Bot shutting down...", ephemeral=False)
    await bot.close()

# -------------------------
# ERROR HANDLING FOR APP COMMANDS
# -------------------------
@tree.error
async def on_app_command_error(interaction: discord.Interaction, error):
    # Basic error handler for app commands
    if isinstance(error, app_commands.MissingPermissions):
        await interaction.response.send_message("You do not have permission to use this command.", ephemeral=True)
    elif isinstance(error, app_commands.CheckFailure):
        await interaction.response.send_message("You do not meet the checks to run this command.", ephemeral=True)
    else:
        try:
            await interaction.response.send_message("An error occurred while processing the command.", ephemeral=True)
        except Exception:
            pass

# -------------------------
# RUN BOT
# -------------------------
if __name__ == "__main__":
    def _is_valid_token(t: str) -> bool:
        if not isinstance(t, str) or not t:
            return False
        # Basic sanity checks: placeholder or obviously-short tokens are invalid
        if t.strip() in ("", "YOUR_BOT_TOKEN_HERE", "REPLACE_WITH_YOUR_TOKEN"):
            return False
        if len(t) < 40:
            return False
        return True

    if not _is_valid_token(TOKEN):
        print("ERROR: Discord token not set or appears invalid.")
        print("Set the token via the DISCORD_TOKEN environment variable or update config.json 'token'.")
        raise SystemExit(1)

    bot.run(TOKEN)
