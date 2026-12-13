"""Слэш-команды: /case, /infouser и /deposit (только владелец)."""
from typing import Optional

import discord
from discord import app_commands

from bolt_economy.cards import send_card

from . import config, game, views
from .catalog import money


async def case(interaction: discord.Interaction):
    await interaction.response.send_message(view=views.home_view(interaction.user))


async def infouser(interaction: discord.Interaction, пользователь: Optional[discord.User] = None):
    target = пользователь or interaction.user
    if target.bot:
        await send_card(interaction, "У ботов нет профиля.", ephemeral=True)
        return
    await interaction.response.send_message(view=views.info_view(interaction.user, target))


async def deposit(interaction: discord.Interaction, пользователь: discord.User, сумма: int):
    if interaction.user.id != config.OWNER_ID:
        await send_card(interaction, "Эта команда доступна только владельцу бота.", ephemeral=True)
        return
    if пользователь.bot:
        await send_card(interaction, "Ботам баланс не нужен.", ephemeral=True)
        return
    if сумма == 0:
        await send_card(interaction, "Сумма не может быть нулевой.", ephemeral=True)
        return
    note = "Пополнение от владельца" if сумма > 0 else "Списание владельцем"
    if not game.deposit(пользователь.id, сумма, note):
        await send_card(
            interaction,
            f"Нельзя списать {money(-сумма)}: на балансе {money(game.balance(пользователь.id))}.",
            ephemeral=True,
        )
        return
    await send_card(
        interaction,
        "## Баланс изменён",
        f"{discord.utils.escape_markdown(пользователь.display_name)}: **{views.signed(сумма)}**",
        f"-# Новый баланс: {money(game.balance(пользователь.id))}",
        color=views.GREEN if сумма > 0 else views.GRAY,
        allowed_mentions=discord.AllowedMentions.none(),
    )


def setup(tree: app_commands.CommandTree):
    tree.add_command(app_commands.Command(
        name="case",
        description="Кейсы: открыть и выиграть деньги, Nitro, TG Premium, TG Stars",
        callback=case,
    ))
    tree.add_command(app_commands.Command(
        name="infouser",
        description="Профиль: баланс, транзакции, голос, инвентарь",
        callback=app_commands.describe(пользователь="Чей профиль показать (по умолчанию твой)")(infouser),
    ))
    tree.add_command(app_commands.Command(
        name="deposit",
        description="Изменить баланс пользователя (только владелец)",
        callback=app_commands.describe(
            пользователь="Кому", сумма="Сколько долларов (минус = списать)"
        )(deposit),
    ))
