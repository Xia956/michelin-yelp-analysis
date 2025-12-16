# Michelin Stars and Crowd Perception: A Comparative Analysis Using Yelp Ratings

**Author:** Yihan Xia  
**Course:** DSCI 510 – Final Project  
**Project Type:** Individual Project  

---

## Project Overview

This project examines whether Michelin star ratings align with crowd-sourced restaurant evaluations on Yelp in the United States. By integrating Michelin Guide data with Yelp ratings and review activity, the analysis compares expert judgment with public perception and explores where these evaluations converge or diverge.

---

## Research Questions

- Is Michelin star level correlated with Yelp ratings?
- How does Yelp review volume vary across Michelin star levels?
- Do price-related patterns help explain differences between expert and crowd evaluations?

---

## Data Sources

- **Michelin Guide** (https://guide.michelin.com)  
  - All Michelin 1-, 2-, and 3-star restaurants in the United States  
  - Attributes include star level, location, cuisine, and price category

- **Yelp Fusion API** (https://www.yelp.com/developers/documentation/v3)  
  - Yelp ratings, review counts, price level (when available), and categories  
  - API requests were executed in controlled batches to respect rate limits

---

## Data Processing

The data pipeline includes:
- Scraping Michelin restaurant lists and details from the official Michelin Guide website (restaurant name, star level, price category, cuisine type, location)
- Collecting Yelp business information using the Yelp Fusion API (ratings, review counts, price categories)
- Matching Michelin restaurants to Yelp businesses using restaurant name and location
- Manual verification of one unmatched restaurant (Mister Jiu’s) due to a special-character name mismatch
- Data cleaning, type conversion, and integration into a final dataset

Final dataset used for analysis: 
`data/raw/michelin_yelp_final.csv`


---

## Analysis

Exploratory data analysis focuses on:
- Distributions of Yelp ratings and review counts
- Comparison of Yelp ratings across Michelin star levels
- Correlation analysis (Spearman and Pearson)
- Exploratory price-related patterns (treated cautiously due to missing data)

---

## Project Structure

```text
michelin-yelp-analysis/
├── data/
│   ├── raw/
│   │   ├── michelin_usa_stars.csv          # Raw Michelin star listings
│   │   ├── michelin_usa_stars_details.csv  # Enriched Michelin restaurant details
│   │   └── yelp_details.csv                # Yelp business information
│   └── processed/
│       └── michelin_with_yelp_final.csv    # Final merged dataset used for analysis
│
├── notebooks/
│   ├── data_cleaning.ipynb                 # Data cleaning, matching, and integration
│   └── eda.ipynb                           # Exploratory data analysis and visualization
│
├── src/
│   ├── get_data_michelin.py                # Scrape Michelin restaurant lists
│   ├── enrich_michelin_details.py          # Scrape detailed Michelin restaurant info
│   └── get_data_yelp.py                    # Fetch Yelp business data via Yelp API
│
├── final_report.pdf                        # Final project report
├── requirements.txt                        # Python dependencies
└── README.md                               # Project overview and documentation
```

---

## API Access

This project uses the Yelp Fusion API to collect restaurant ratings, review counts, and price information.

To run the Yelp data collection script, please set your Yelp API key as an environment variable:

**macOS / Linux**
```bash
export YELP_API_KEY="YOUR_API_KEY"
```

**Windows (PowerShell / Command Prompt)**
```bash
setx YELP_API_KEY "YOUR_API_KEY"
```

---

## Limitations

- Michelin ratings reflect expert evaluation in selected cities only
- Yelp ratings capture crowd perception and popularity effects
- Yelp price data is missing for a non-random subset of restaurants
- Analysis is cross-sectional and does not account for time dynamics

---

## How to Run

### 1) Install dependencies
```bash
pip install -r requirements.txt
```

### 2) (Optional) Set Yelp API key as an environment variable
```powershell
setx YELP_API_KEY "YOUR_API_KEY"
```

### 3) (Optional) Re-run data collection (data already provided under data/raw/)
```bash
python src/get_data_michelin.py
python src/enrich_michelin_details.py
python src/get_data_yelp.py
```

### 4) Run notebooks

Open and run:

- `notebooks/data_cleaning.ipynb`
- `notebooks/eda.ipynb`
