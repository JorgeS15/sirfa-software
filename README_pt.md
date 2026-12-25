# SIRFA: software para PC

[English version](README.md)

O **SIRFA** (*Sistema de Interrogação por Radiofrequência para Autenticação*) é um leitor portátil que autentica produtos pela sua resposta espectral. Emite um tom de cada vez entre **4 e 8 GHz** por uma antena e mede a potência recebida numa segunda antena.

Este repositório contém o programa para Windows do leitor. Liga-se por porta série, envia comandos, lê tags e exporta as respostas como imagem ou ficheiro CSV.

## Sobre o projeto

O SIRFA é um projeto académico, desenvolvido na unidade curricular de Projeto da Licenciatura em Engenharia Eletrotécnica e de Computadores da Escola Superior de Tecnologia e Gestão (ESTG) da Universidade de Leiria e Oeste (ULO), no ano letivo de 2026/2027.

Está dividido em quatro repositórios:

| Repositório | Conteúdo | Online |
|---|---|---|
| [sirfa-hardware](https://github.com/JorgeS15/sirfa-hardware) | Esquemas e placas de circuito impresso, em KiCad | [Vista 3D das placas](https://jorges15.github.io/sirfa-hardware/) |
| [sirfa-firmware](https://github.com/JorgeS15/sirfa-firmware) | Programa do microcontrolador e leitor simulado | [Simulador do leitor](https://jorges15.github.io/sirfa-firmware/) |
| **sirfa-software** | Programa para Windows que controla o leitor e exporta as medições |  |
| [sirfa-rf-budget](https://github.com/JorgeS15/sirfa-rf-budget) | Ferramenta de análise usada para dimensionar as cadeias TX e RX | [Balanço RF](https://jorges15.github.io/sirfa-rf-budget/) |

## Estrutura

| Pasta | Conteúdo |
|---|---|
| `src/` | O programa |
| `tests/` | Testes automáticos |
| `docs/` | [Guia do utilizador](docs/user-guide.md) e [descrição do código](docs/architecture.md), em inglês |

O protocolo série está definido no [sirfa-firmware](https://github.com/JorgeS15/sirfa-firmware/blob/main/docs/protocol.md).

## Correr no Windows

É preciso o Python 3.11 ou mais recente.

```
py -m venv .venv
.venv\Scripts\activate
pip install -e .
python -m sirfa_software
```

Cada execução dos testes no GitHub também gera o `SIRFA.exe`, que não precisa do Python. Está em Actions, no artefacto `SIRFA-windows`.

## Utilização

1. Escolher a porta série do leitor e carregar em **Connect**. Sem placa, escolher **Demo reader**.
2. Carregar em **RF on** e esperar por "RF ready".
3. Registar, identificar, verificar ou ler uma tag, ou usar o controlo manual.
4. Exportar a imagem ou o ficheiro CSV.

O [guia do utilizador](docs/user-guide.md) explica cada página, o que o gráfico mostra, os ficheiros e o que verificar quando a placa não liga.

## Testes

```
pip install -e .[dev]
python -m pytest
```

A [descrição do código](docs/architecture.md) diz o que faz cada pasta, como um comando vai até ao leitor e volta, e onde acrescentar um comando, uma definição ou uma página.

## Estado atual

O programa foi testado com o leitor de demonstração, com o leitor simulado do sirfa-firmware 0.10.2 e através de uma porta série virtual. Ainda não foi testado com uma placa real.

## Autor

Jorge Santos, ESTG, Universidade de Leiria e Oeste.

Orientador: Professor Doutor Luís Miguel Moreira Mendes.
