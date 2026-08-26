Packsmith
Minecraft Modpack Diagnosis & Repair Tool

Packsmith is a desktop tool designed to diagnose broken Minecraft modpacks, identify likely compatibility problems, find possible fixes, and verify those fixes before applying them.

The goal is simple:

Broken modpack → Diagnose → Find fixes → Test → Verify → Apply

Packsmith is currently a working prototype.

What Packsmith Does

Packsmith analyzes a Minecraft instance and looks for common causes of crashes and compatibility problems.

Currently supported
Scans Minecraft mod JARs
Reads mod metadata
Detects missing dependencies
Detects incompatible dependency versions
Detects duplicate mods
Checks Minecraft and mod-loader compatibility
Analyzes crash logs
Detects useful Mixin/ClassNotFound crash evidence
Uses the Modrinth API to find mod information and possible versions
Generates repair candidates
Creates isolated test environments
Supports .mrpack modpack importing
Provides backup and rollback functionality
Provides a desktop GUI
Re-analyzes an instance after a proposed repair
How It Works

Packsmith is built around a repair pipeline:

                 ┌───────────────┐
                 │ Minecraft     │
                 │ Modpack       │
                 └───────┬───────┘
                         │
                         ▼
                ┌─────────────────┐
                │      SCAN       │
                │                 │
                │ Mods            │
                │ Dependencies    │
                │ Versions        │
                │ Crash logs      │
                └────────┬────────┘
                         │
                         ▼
                ┌─────────────────┐
                │    DIAGNOSE     │
                │                 │
                │ Find conflicts  │
                │ Find missing    │
                │ dependencies    │
                │ Analyze crashes │
                └────────┬────────┘
                         │
                         ▼
                ┌─────────────────┐
                │   FIND FIXES    │
                │                 │
                │ Modrinth        │
                │ Compatible      │
                │ versions        │
                │ Dependencies    │
                └────────┬────────┘
                         │
                         ▼
                ┌─────────────────┐
                │      TEST       │
                │                 │
                │ Isolated test   │
                │ environment     │
                └────────┬────────┘
                         │
                         ▼
                ┌─────────────────┐
                │     VERIFY      │
                │                 │
                │ Did the problem │
                │ actually go     │
                │ away?           │
                └────────┬────────┘
                         │
                         ▼
                ┌─────────────────┐
                │      APPLY      │
                │                 │
                │ Backup + repair │
                │ original pack   │
                └─────────────────┘

The important principle is that Packsmith should not blindly modify a modpack.

A proposed change should be tested first whenever possible.

Example Problems

Packsmith is designed to help with problems such as:

Missing dependency
Mod A requires Mod B
Mod B is not installed

→ Find compatible Mod B
→ Add it as a repair candidate
Incorrect dependency version
Mod A requires Library X >= 2.4

Installed:
Library X 2.1

→ Find compatible version
→ Test candidate
→ Verify
Duplicate mods
Found:

example-mod-1.4.jar
example-mod-1.5.jar

→ Report duplicate
→ Suggest removing the incompatible copy
Crash evidence

Packsmith can inspect crash logs for useful evidence such as:

Mixin errors
ClassNotFound errors
Missing dependency errors
Mod-loading failures
Version-related failures

This evidence can be used when generating repair candidates.

Modrinth Integration

Packsmith uses the Modrinth API to retrieve mod information and investigate possible compatible versions and dependencies.

This allows the repair process to work with real mod metadata instead of relying entirely on hardcoded information.

API results are cached where appropriate to reduce unnecessary requests.

Safety

Packsmith is designed around the idea that repairing a modpack should be reversible.

Before applying changes, Packsmith can create a backup of the original instance.

This allows changes to be rolled back if necessary.

The intended workflow is:

Original instance
       │
       ▼
    Backup
       │
       ▼
 Proposed repair
       │
       ▼
   Test/verify
       │
   ┌───┴────┐
   │        │
Success   Failure
   │        │
   ▼        ▼
 Apply    Rollback
.mrpack Support

Packsmith can import Modrinth .mrpack modpacks.

This makes it possible to analyze modpacks without requiring the user to manually extract and prepare every file.

Desktop Interface

Packsmith currently uses a desktop GUI built with Tkinter.

The interface is intended to make the repair process understandable rather than forcing users to manually inspect logs and mod files.

Current Status
Working Prototype

Packsmith is currently an early prototype.

Implemented functionality includes the core diagnosis and repair pipeline, Modrinth metadata integration, modpack scanning, repair candidates, isolated test environments, backups/rollback, .mrpack importing, and the desktop interface.

However, some parts are still simulated or incomplete.

Current limitations

The prototype does not yet fully launch a real Minecraft instance for automated verification.

Current verification relies on static re-analysis rather than claiming that Minecraft successfully launched when it did not actually launch.

Modrinth file downloading and some repair operations are also still under development.

Roadmap
Phase 1 — Prototype
 Mod scanning
 Metadata parsing
 Dependency analysis
 Duplicate detection
 Crash-log analysis
 Modrinth API integration
 Repair candidates
 Test environments
 Backup/rollback
 .mrpack importing
 Desktop interface
Phase 2 — Real Testing
 Download real mod files
 Create complete isolated Minecraft instances
 Launch Minecraft automatically
 Detect successful startup
 Capture startup/crash logs
 Automatically compare results
 Verify repairs using real Minecraft launches
Phase 3 — Automated Repair
 Automatically apply verified fixes
 Test multiple candidate versions
 Rank repair candidates
 Handle more complex dependency chains
 Improve crash diagnosis
 Improve Forge/Fabric/Quilt compatibility analysis
Phase 4 — Production
 Stable desktop application
 Improved UI
 More Minecraft loaders and versions
 Better performance
 More comprehensive mod metadata
 Automated update system
 Production-ready error handling
Project Structure
Packsmith/
├── app/
├── core/
├── providers/
├── tests/
├── demo/
└── README.md

The exact structure may change as development continues.

Running Packsmith

Clone the repository:

git clone https://github.com/aleksandrorlov1999212-byte/packsmith.git
cd packsmith

Install the required dependencies:

pip install -r requirements.txt

Run the application:

python main.py

The exact entry point and dependencies may change while the prototype is being developed.

Demo Instance

A demo broken modpack is included in:

demo_instances/broken_pack

The demo is designed to demonstrate Packsmith's diagnosis and repair workflow.

It contains example problems including:

Duplicate mods
A dependency version mismatch
Another library version mismatch
Crash-log evidence

The repair system can analyze the instance, generate repair candidates, test candidates, and report the result.

Architecture

Packsmith is designed with modular components so individual systems can be replaced or expanded without rewriting the entire application.

Important components include:

Scanner

Responsible for inspecting Minecraft instances and extracting information from mod files, metadata, logs, and crash reports.

Diagnostic Engine

Analyzes the collected information and identifies problems such as:

Missing dependencies
Version mismatches
Duplicate mods
Loader compatibility issues
Crash evidence
Mod Provider

Provides an abstraction for external mod repositories.

The current implementation includes a Modrinth provider.

The architecture is designed so additional providers can be added later.

Repair Engine

Coordinates the repair process:

DIAGNOSE
   ↓
FIND POSSIBLE FIXES
   ↓
TEST
   ↓
VERIFY
   ↓
APPLY
Test Environment

Provides an isolated environment where proposed changes can be tested without modifying the user's original instance.

Backup System

Creates backups before changes are applied and supports rollback.

Prototype / Known Limitations

Packsmith is intentionally transparent about what the prototype does and does not currently do.

Real Minecraft launching

Real Minecraft launching is not yet implemented in the current prototype.

The current test environment performs static re-analysis of the isolated test instance, or can run a configured test command.

The architecture is designed so a real Minecraft launcher can replace or extend this system later.

Mod downloads

The Modrinth provider currently retrieves metadata from the real Modrinth API.

Actual downloading and installation of replacement mod files is still under development.

Cloud testing

Cloud-based test environments are planned but are not currently implemented.

CurseForge

A CurseForge provider is not currently implemented.

The provider interface is designed to allow additional mod sources to be added later.

Philosophy

Packsmith is built around one idea:

Don't just tell the user that their modpack is broken. Try to figure out why, find a possible repair, test it, and only then apply it.

Minecraft modpacks can contain hundreds of interacting mods and dependencies.

Manually finding the problematic mod, finding a compatible version, testing it, and repeating the process can take a significant amount of time.

Packsmith aims to automate as much of that process as possible.

Why Packsmith?

Traditional troubleshooting often looks like:

Minecraft crashes
       ↓
Read crash log
       ↓
Search Google
       ↓
Try removing a mod
       ↓
Launch Minecraft
       ↓
Crash again
       ↓
Try another version
       ↓
Launch again
       ↓
Repeat

Packsmith aims to turn that into:

Minecraft crashes
       ↓
Packsmith diagnoses the instance
       ↓
Finds possible causes
       ↓
Finds possible fixes
       ↓
Tests candidates
       ↓
Verifies the result
       ↓
Applies the verified repair

The long-term goal is to make complex modpack troubleshooting significantly less manual.

Next Steps

The immediate development priorities are:

Connect Modrinth file downloads to the repair system
Implement real Minecraft test execution
Capture and analyze real startup/crash results
Improve automated repair selection
Add more dependency and crash-diagnosis cases
Add additional mod providers
Improve the desktop interface
Build toward a stable production release
Project Status

Prototype — actively developing

Packsmith is not yet intended to replace established Minecraft launchers or mod managers.

The current goal is to develop the automated diagnosis, repair, and verification system that could eventually become a production-quality tool.

License

See the repository for the current license information.

Author

Aleksandr Orlov

GitHub:

https://github.com/aleksandrorlov1999212-byte

Project:

https://github.com/aleksandrorlov1999212-byte/packsmith
