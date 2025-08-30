# Entity Dependency Extractor and Importer

A Python script that extracts a single entity and all its dependencies from a Metabase YAML dump, and optionally imports them into another Metabase instance. The script maintains the folder structure and copies all related files to a new directory.

## Features

- **🔍 Entity Extraction**: Extract a single entity (card, dashboard) and all its dependencies
- **🌳 Dependency Resolution**: Automatically finds and includes all related collection files
- **📁 Structure Preservation**: Maintains the original folder structure
- **📦 Archive Creation**: Creates compressed `.tgz` archives for easy distribution
- **🔄 Cross-Instance Import**: Import extracted entities into another Metabase instance
- **⚡ Automated Workflow**: Download → Extract → Process → Archive → Import (optional)
- **🧹 Clean Output**: Suppresses YAML parsing warnings for clean logs
- **🔧 Flexible Configuration**: Command-line arguments for all parameters

## What Gets Extracted

The script extracts the following dependencies:

### For Cards:
- The card file itself
- All parent collection files (recursively)
- Collection files found in directory structure
- Settings file (if available)

### For Dashboards:
- The dashboard file itself
- All cards referenced in the dashboard (`card_id` in `dashcards`)
- All parent collection files (recursively)
- Collection files found in directory structure
- Settings file (if available)

### Collection Hierarchy:
The script automatically detects and includes:
- Immediate parent collections (via `collection_id`)
- Higher-level parent collections (via `parent_id`)
- Collection files found in directory structure (e.g., `_automatically_generated_dashboards`)

## Requirements

- Python 3.6+
- `requests` library
- `pyyaml` library
- `pathlib` (included in Python 3.4+)
- `argparse` (included in Python standard library)
- `tempfile` (included in Python standard library)
- `tarfile` (included in Python standard library)
- `shutil` (included in Python standard library)

## Installation

1. Clone or download the script
2. Install required dependencies:
   ```bash
   pip install requests pyyaml
   ```

## Usage

### Basic Extraction

Extract an entity and its dependencies:

```bash
python3 extract_entity.py <entity_id> [output_dir] \
  --source-metabase-instance <url> \
  --source-metabase-api-key <key>
```

### Extraction with Import

Extract an entity and import it into another Metabase instance:

```bash
python3 extract_entity.py <entity_id> [output_dir] \
  --source-metabase-instance <url> \
  --source-metabase-api-key <key> \
  --destination-metabase-instance <url> \
  --destination-metabase-api-key <key>
```

## Arguments

| Argument | Required | Description |
|----------|----------|-------------|
| `entity_id` | Yes | The entity ID to extract (e.g., `ti4-V9CX2ynp24IqtMTka`) |
| `output_dir` | No | Output directory (default: `extracted_entity`) |
| `--source-metabase-instance` | Yes | Source Metabase instance URL (e.g., `localhost:3001`) |
| `--source-metabase-api-key` | Yes | Source Metabase API key |
| `--destination-metabase-instance` | No | Destination Metabase instance URL (e.g., `localhost:3002`) |
| `--destination-metabase-api-key` | No | Destination Metabase API key |
| `--keep-temp` | No | Keep temporary files (for debugging) |

## Examples

### Example 1: Extract a Card

```bash
python3 extract_entity.py ti4-V9CX2ynp24IqtMTka my_extraction \
  --source-metabase-instance localhost:3001 \
  --source-metabase-api-key mb_zHjISAVmcfmvtTVlorDqoleNd+pxrEv4UAeotVY/rLY=
```

## Workflow

The script performs the following steps:

1. **Download**: Makes a POST request to `{source_instance}/api/ee/serialization/export` to download the Metabase data
2. **Extract**: Uncompresses the downloaded `.tgz` file to a temporary directory
3. **Scan**: Scans all YAML files to build a mapping of `entity_id` to file paths
4. **Resolve Dependencies**: Finds all dependencies for the specified entity:
   - Direct entity file
   - Parent collection files (recursively)
   - Collection files from directory structure
   - Card dependencies (for dashboards)
5. **Copy**: Copies all dependency files maintaining the original folder structure
6. **Archive**: Creates a compressed `.tgz` archive of the extracted files
7. **Import** (optional): If destination parameters are provided, uploads the archive to the destination Metabase instance
8. **Cleanup**: Removes temporary files (unless `--keep-temp` is specified)

## Output Structure

The extracted files maintain the original Metabase folder structure:

```
extracted_entity/
├── collections/
│   ├── YMMnc4LZylL0ollW2IFD7_automatically_generated_dashboards/
│   │   ├── YMMnc4LZylL0ollW2IFD7_automatically_generated_dashboards.yaml
│   │   └── mCNdzuA91F-dsidME2vRm_a_look_at_people/
│   │       ├── cards/
│   │       │   └── ti4-V9CX2ynp24IqtMTka_per_source.yaml
│   │       └── mCNdzuA91F-dsidME2vRm_a_look_at_people.yaml
│   └── HyB3nRtqb7pBPhFG26evI_examples/
│       └── HyB3nRtqb7pBPhFG26evI_examples.yaml
└── settings.yaml (if available)
```

## API Endpoints Used

### Source Instance
- **POST** `{source_instance}/api/ee/serialization/export?settings=false&data_model=false`
  - Headers: `x-api-key: {source_api_key}`
  - Downloads the complete Metabase data as a `.tgz` file

### Destination Instance
- **POST** `{destination_instance}/api/ee/serialization/import`
  - Headers: `x-api-key: {destination_api_key}`
  - Body: Multipart form data with the extracted `.tgz` file
  - Imports the extracted entities into the destination instance

## Debugging

Use the `--keep-temp` flag to preserve temporary files for debugging:

```bash
python3 extract_entity.py ti4-V9CX2ynp24IqtMTka debug_output \
  --source-metabase-instance localhost:3001 \
  --source-metabase-api-key your_api_key \
  --keep-temp
```

## License

This script is provided as-is for educational and development purposes. Please ensure you have proper authorization to extract and import data from/to Metabase instances.
