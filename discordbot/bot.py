
# discord_mod_bot.py
import discord
from discord.ext import commands
import json
import os
from datetime import datetime

# ------------- Configuration -------------
PREFIX = ","
WARN_FILE = "warns.json"
INTENTS = discord.Intents.default()
INTENTS.members = True  # required to fetch members, mute, etc.
# -----------------------------------------

bot = commands.Bot(command_prefix=PREFIX, intents=INTENTS, help_command=commands.DefaultHelpCommand(no_category='Commands'))

# Load / save warnings
def load_warns():
    if not os.path.isfile(WARN_FILE):
        return {}
    with open(WARN_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_warns(data):
    with open(WARN_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

warns = load_warns()  # structure: {str(guild_id): {str(user_id): [ {reason, mod_id, timestamp}, ... ] } }

# Utility: ensure guild dicts exist
def ensure_guild_user(guild_id, user_id):
    g = warns.setdefault(str(guild_id), {})
    u = g.setdefault(str(user_id), [])

async def get_or_create_muted_role(guild: discord.Guild):
    role = discord.utils.get(guild.roles, name="Muted")
    if role:
        return role
    # Create role with no perms and color gray
    try:
        role = await guild.create_role(name="Muted", reason="Needed for muting members")
    except discord.Forbidden:
        return None
    # Set channel overrides to prevent sending messages & speaking
    for channel in guild.channels:
        try:
            await channel.set_permissions(role,
                                          send_messages=False,
                                          speak=False,
                                          add_reactions=False,
                                          read_messages=True)
        except Exception:
            # ignore channels we can't edit
            pass
    return role

# ---------- Moderation commands ----------

@bot.command(name="ban")
@commands.has_permissions(ban_members=True)
async def ban(ctx, member: discord.Member, *, reason: str = None):
    try:
        await member.ban(reason=reason)
        await ctx.send(f"🔨 {member.mention} has been banned. Reason: {reason or 'No reason provided.'}")
    except Exception as e:
        await ctx.send(f"Failed to ban {member.mention}: {e}")

@bot.command(name="unban")
@commands.has_permissions(ban_members=True)
async def unban(ctx, *, user_identifier: str):
    # Accept formats: name#discrim or user id
    banned = await ctx.guild.bans()
    # try by id
    user = None
    if user_identifier.isdigit():
        uid = int(user_identifier)
        for ban_entry in banned:
            if ban_entry.user.id == uid:
                user = ban_entry.user
                break
    else:
        # name#1234
        if "#" in user_identifier:
            name, discrim = user_identifier.split("#", 1)
            for ban_entry in banned:
                u = ban_entry.user
                if u.name == name and u.discriminator == discrim:
                    user = u
                    break
    if not user:
        return await ctx.send("Could not find that banned user. Use ID or name#discrim.")
    try:
        await ctx.guild.unban(user)
        await ctx.send(f"✅ Unbanned {user.mention}.")
    except Exception as e:
        await ctx.send(f"Failed to unban: {e}")

@bot.command(name="kick")
@commands.has_permissions(kick_members=True)
async def kick(ctx, member: discord.Member, *, reason: str = None):
    try:
        await member.kick(reason=reason)
        await ctx.send(f"👢 {member.mention} has been kicked. Reason: {reason or 'No reason provided.'}")
    except Exception as e:
        await ctx.send(f"Failed to kick {member.mention}: {e}")

@bot.command(name="mute")
@commands.has_permissions(manage_roles=True)
async def mute(ctx, member: discord.Member, *, reason: str = None):
    role = await get_or_create_muted_role(ctx.guild)
    if role is None:
        return await ctx.send("I couldn't create or find a Muted role. Check my permissions.")
    try:
        await member.add_roles(role, reason=reason)
        await ctx.send(f"🔇 {member.mention} has been muted. Reason: {reason or 'No reason provided.'}")
    except Exception as e:
        await ctx.send(f"Failed to mute {member.mention}: {e}")

@bot.command(name="unmute")
@commands.has_permissions(manage_roles=True)
async def unmute(ctx, member: discord.Member):
    role = discord.utils.get(ctx.guild.roles, name="Muted")
    if role is None:
        return await ctx.send("No Muted role exists.")
    try:
        await member.remove_roles(role, reason=f"Unmuted by {ctx.author}")
        await ctx.send(f"🔊 {member.mention} has been unmuted.")
    except Exception as e:
        await ctx.send(f"Failed to unmute {member.mention}: {e}")

# ---------- Warn system ----------

@bot.command(name="warn")
@commands.has_permissions(manage_messages=True)
async def warn(ctx, member: discord.Member, *, reason: str = "No reason provided."):
    ensure_guild_user(ctx.guild.id, member.id)
    entry = {
        "reason": reason,
        "mod_id": ctx.author.id,
        "timestamp": datetime.utcnow().isoformat() + "Z"
    }
    warns[str(ctx.guild.id)][str(member.id)].append(entry)
    save_warns(warns)
    await ctx.send(f"⚠️ {member.mention} has been warned. Reason: {reason}")
    # optional: DM the user
    try:
        await member.send(f"You were warned in **{ctx.guild.name}** by **{ctx.author}**. Reason: {reason}")
    except Exception:
        pass

@bot.command(name="clearwarn")
@commands.has_permissions(manage_messages=True)
async def clearwarn(ctx, member: discord.Member):
    g = warns.get(str(ctx.guild.id), {})
    if str(member.id) not in g or not g[str(member.id)]:
        return await ctx.send(f"{member.mention} has no warnings.")
    g[str(member.id)] = []
    warns[str(ctx.guild.id)] = g
    save_warns(warns)
    await ctx.send(f"🧹 Cleared all warnings for {member.mention}.")

@bot.command(name="clearwarnall")
@commands.has_permissions(administrator=True)
async def clearwarnall(ctx):
    # Remove all warns for this guild
    if str(ctx.guild.id) in warns:
        warns.pop(str(ctx.guild.id))
        save_warns(warns)
    await ctx.send("🗑️ All warnings in this server have been cleared.")

@bot.command(name="checkwarns")
@commands.has_permissions(manage_messages=True)
async def checkwarns(ctx, member: discord.Member = None):
    # shows warns for a user or self
    if member is None:
        member = ctx.author
    g = warns.get(str(ctx.guild.id), {})
    user_warns = g.get(str(member.id), [])
    if not user_warns:
        return await ctx.send(f"{member.mention} has no warnings.")
    embed = discord.Embed(title=f"Warnings for {member}", color=discord.Color.orange())
    for i, w in enumerate(user_warns, start=1):
        mod = ctx.guild.get_member(w.get("mod_id"))
        mod_str = mod.mention if mod else f"ID: {w.get('mod_id')}"
        embed.add_field(name=f"#{i} — {w.get('timestamp')}", value=f"By: {mod_str}\nReason: {w.get('reason')}", inline=False)
    await ctx.send(embed=embed)

# ---------- Errors ----------
@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("You don't have permissions to use this command.")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Missing required argument. Check the command usage.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Bad argument. Make sure you supplied a correct member or ID.")
    else:
        # For debugging: you may want to log error in a file in production
        await ctx.send(f"An error occurred: {str(error)}")

# ---------- Ready ----------
@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print("------")

# --------- Run bot ----------
if __name__ == "__main__":
    TOKEN = "MTQ0NDQwMDkzMjI1NDEyMTk4Ng.Gb6YYv.NUSzB-wf5W28yQe74etXjqqeTGqgFg_xhvGX1I"
    bot.run(TOKEN)
