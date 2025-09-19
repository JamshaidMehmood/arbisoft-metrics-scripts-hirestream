import requests
from datetime import datetime
from dateutil import parser
import statistics
from collections import defaultdict
import re
import json
import os
import sys
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.patches import Rectangle
import numpy as np

# Configuration - Set these as environment variables
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
OWNER = os.getenv("GITHUB_OWNER") 
REPO = os.getenv("GITHUB_REPO")

# Validate required environment variables
if not GITHUB_TOKEN:
    print("Error: GITHUB_TOKEN environment variable is required")
    print("Please set it with: export GITHUB_TOKEN=your_token_here")
    sys.exit(1)

if not OWNER:
    print("Error: GITHUB_OWNER environment variable is required")
    print("Please set it with: export GITHUB_OWNER=your_github_username")
    sys.exit(1)

if not REPO:
    print("Error: GITHUB_REPO environment variable is required")
    print("Please set it with: export GITHUB_REPO=your_repository_name")
    sys.exit(1)

HEADERS = {
    "Authorization": f"token {GITHUB_TOKEN}",
    "Accept": "application/vnd.github+json",
}

# Configuration: Choose grouping method
GROUPING = "monthly"  # Options: "monthly", "semi-monthly"

# Date filtering configuration
START_DATE = "2025-04-01"  # Format: YYYY-MM-DD, set to None to disable
END_DATE = None  # Format: YYYY-MM-DD, set to None to disable (includes all dates after START_DATE)

def get_prs():
    prs = []
    page = 1
    while True:
        url = f"https://api.github.com/repos/{OWNER}/{REPO}/pulls?state=closed&per_page=100&page={page}"
        response = requests.get(url, headers=HEADERS)
        data = response.json()
        if not data:
            break
        prs.extend(data)
        page += 1
        print(f"Page {page}, PRs fetched: {len(data)}")  # Debugging output to track progress
    return prs

def get_first_review_time(pr_number):
    url = f"https://api.github.com/repos/{OWNER}/{REPO}/pulls/{pr_number}/reviews"
    response = requests.get(url, headers=HEADERS)
    
    # Check if the API request was successful
    if response.status_code != 200:
        print(f"API error for PR #{pr_number}: {response.status_code}")
        return None
    
    reviews = response.json()
    if not reviews:
        return None
    
    print(f"PR #{pr_number} has {len(reviews)} reviews")  # Debugging output
    
    # Find the first review with a valid submitted_at timestamp
    for review in reviews:
        if "submitted_at" in review and review["submitted_at"]:
            return parser.parse(review["submitted_at"])
    
    # If no valid review timestamp found
    print(f"No valid review timestamp found for PR #{pr_number}")
    return None

def get_pr_comments_count(pr_number):
    """Get total number of comments for a PR (issue comments + review comments)"""
    # Get issue comments (general PR comments)
    issue_comments_url = f"https://api.github.com/repos/{OWNER}/{REPO}/issues/{pr_number}/comments"
    issue_response = requests.get(issue_comments_url, headers=HEADERS)
    issue_comments = issue_response.json() if issue_response.status_code == 200 else []
    
    # Handle case where API returns error object instead of list
    if not isinstance(issue_comments, list):
        issue_comments = []

    # Get review comments (line-specific comments)
    review_comments_url = f"https://api.github.com/repos/{OWNER}/{REPO}/pulls/{pr_number}/comments"
    review_response = requests.get(review_comments_url, headers=HEADERS)
    review_comments = review_response.json() if review_response.status_code == 200 else []
    
    # Handle case where API returns error object instead of list
    if not isinstance(review_comments, list):
        review_comments = []

    total_comments = len(issue_comments) + len(review_comments)
    # print(f"PR #{pr_number} has {len(issue_comments)} issue comments + {len(review_comments)} review comments = {total_comments} total")

    return total_comments

def get_pr_comment_details(pr_number):
    """Get detailed comment information for analysis"""
    comments_data = []
    
    # Get issue comments (general PR comments)
    issue_comments_url = f"https://api.github.com/repos/{OWNER}/{REPO}/issues/{pr_number}/comments"
    issue_response = requests.get(issue_comments_url, headers=HEADERS)
    if issue_response.status_code == 200:
        issue_comments = issue_response.json()
        if isinstance(issue_comments, list):
            for comment in issue_comments:
                comments_data.append({
                    'type': 'general',
                    'body': comment.get('body', ''),
                    'author': comment.get('user', {}).get('login', 'unknown')
                })

    # Get review comments (line-specific comments)
    review_comments_url = f"https://api.github.com/repos/{OWNER}/{REPO}/pulls/{pr_number}/comments"
    review_response = requests.get(review_comments_url, headers=HEADERS)
    if review_response.status_code == 200:
        review_comments = review_response.json()
        if isinstance(review_comments, list):
            for comment in review_comments:
                comments_data.append({
                    'type': 'review',
                    'body': comment.get('body', ''),
                    'author': comment.get('user', {}).get('login', 'unknown')
                })
    
    return comments_data

def categorize_comment(comment_body):
    """Categorize comment based on content"""
    comment_lower = comment_body.lower()
    
    # Style/formatting patterns
    style_patterns = [
        r'\bstyle\b', r'\bformat\b', r'\bindent\b', r'\bspacing\b', 
        r'\bnaming\b', r'\bconvention\b', r'\blint\b', r'\bprettier\b',
        r'\besLint\b', r'\bwhitespace\b', r'\bsemicolon\b'
    ]
    
    # Logic/design patterns  
    logic_patterns = [
        r'\blogic\b', r'\balgorithm\b', r'\bdesign\b', r'\barchitecture\b',
        r'\brefactor\b', r'\boptimiz\b', r'\bperformance\b', r'\befficient\b',
        r'\bcomplexity\b', r'\bsimplify\b', r'\bapproach\b'
    ]
    
    # Bug/error patterns
    bug_patterns = [
        r'\bbug\b', r'\berror\b', r'\bfix\b', r'\bissue\b', r'\bproblem\b',
        r'\bcrash\b', r'\bfail\b', r'\bwrong\b', r'\bincorrect\b', r'\bbroken\b'
    ]
    
    # Security patterns
    security_patterns = [
        r'\bsecurity\b', r'\bvulnerable\b', r'\bsanitiz\b', r'\bvalidat\b',
        r'\bauth\b', r'\bpermission\b', r'\bsql injection\b', r'\bxss\b'
    ]
    
    # Test patterns
    test_patterns = [
        r'\btest\b', r'\bcoverage\b', r'\bunit test\b', r'\bmock\b',
        r'\bassertion\b', r'\bspec\b', r'\bscenario\b'
    ]
    
    # Documentation patterns
    doc_patterns = [
        r'\bdocument\b', r'\bcomment\b', r'\bexplain\b', r'\bclarify\b',
        r'\breadme\b', r'\bdocstring\b', r'\bjsdoc\b'
    ]
    
    for pattern in style_patterns:
        if re.search(pattern, comment_lower):
            return 'style'
    
    for pattern in logic_patterns:
        if re.search(pattern, comment_lower):
            return 'design'
    
    for pattern in bug_patterns:
        if re.search(pattern, comment_lower):
            return 'bug'
    
    for pattern in security_patterns:
        if re.search(pattern, comment_lower):
            return 'security'
    
    for pattern in test_patterns:
        if re.search(pattern, comment_lower):
            return 'testing'
    
    for pattern in doc_patterns:
        if re.search(pattern, comment_lower):
            return 'documentation'
    
    return 'other'

def analyze_review_patterns(periods_data):
    """Analyze patterns in review data"""
    observations = []
    
    # Analyze time patterns
    sorted_periods = sorted(periods_data.keys())
    recent_periods = sorted_periods[-3:] if len(sorted_periods) >= 3 else sorted_periods
    
    recent_avg_times = []
    for period in recent_periods:
        if periods_data[period]['time_deltas']:
            avg_time = statistics.mean(periods_data[period]['time_deltas'])
            recent_avg_times.append(avg_time)
    
    if recent_avg_times:
        recent_avg = statistics.mean(recent_avg_times)
        if recent_avg > 72:  # More than 3 days
            observations.append("Recent review times are consistently slow (>3 days average)")
        elif recent_avg < 24:  # Less than 1 day
            observations.append("Recent review times show good responsiveness (<1 day average)")
    
    # Analyze comment patterns
    all_comment_counts = []
    for period in periods_data.values():
        all_comment_counts.extend(period['comment_counts'])
    
    if all_comment_counts:
        avg_comments = statistics.mean(all_comment_counts)
        if avg_comments < 1:
            observations.append("Low comment engagement suggests reviews may be superficial")
        elif avg_comments > 3:
            observations.append("High comment engagement indicates thorough review process")
    
    # Analyze variance
    all_times = []
    for period in periods_data.values():
        all_times.extend(period['time_deltas'])
    
    if len(all_times) > 1:
        time_std = statistics.stdev(all_times)
        time_mean = statistics.mean(all_times)
        if time_std > time_mean:
            observations.append("High variance in review times suggests inconsistent process")
    
    return observations

def create_visualizations(periods_data, all_time_deltas, all_comment_counts):
    """Create various charts for the metrics"""
    
    # Set up the plotting style
    plt.style.use('default')
    plt.rcParams['figure.figsize'] = (12, 8)
    plt.rcParams['font.size'] = 10
    
    # Prepare data for plotting
    sorted_periods = sorted(periods_data.keys())
    period_names = [format_period_name(period) for period in sorted_periods]
    
    avg_review_times = []
    avg_comments = []
    pr_counts = []
    
    for period in sorted_periods:
        time_deltas = periods_data[period]['time_deltas']
        comment_counts = periods_data[period]['comment_counts']
        
        if time_deltas:
            avg_review_times.append(statistics.mean(time_deltas))
            avg_comments.append(statistics.mean(comment_counts) if comment_counts else 0)
            pr_counts.append(len(time_deltas))
        else:
            avg_review_times.append(0)
            avg_comments.append(0)
            pr_counts.append(0)
    
    # Create the main dual-axis chart (similar to your sample)
    create_dual_axis_chart(period_names, avg_review_times, avg_comments, pr_counts)
    
    # Create additional analysis charts
    create_distribution_charts(all_time_deltas, all_comment_counts)
    create_trend_analysis_chart(sorted_periods, periods_data)
    
    print(f"\n📊 Charts saved as:")
    print(f"   • review_metrics_overview.png - Main dual-axis chart")
    print(f"   • review_time_distribution.png - Review time distribution")
    print(f"   • comment_distribution.png - Comment count distribution") 
    print(f"   • trend_analysis.png - Detailed trend analysis")

def create_dual_axis_chart(period_names, avg_review_times, avg_comments, pr_counts):
    """Create dual-axis line chart similar to the sample"""
    
    fig, ax1 = plt.subplots(figsize=(14, 8))
    
    # Convert review times from hours to a more readable scale
    # If average is > 100 hours, show in days; otherwise show in hours
    max_time = max(avg_review_times) if avg_review_times else 0
    if max_time > 100:
        display_times = [t/24 for t in avg_review_times]  # Convert to days
        time_unit = "days"
    else:
        display_times = avg_review_times
        time_unit = "hours"
    
    # Plot review times (blue line)
    color1 = '#4285f4'  # Google blue
    ax1.set_xlabel('Time Period', fontsize=12, fontweight='bold')
    ax1.set_ylabel(f'Avg Review Time ({time_unit})', color=color1, fontsize=12, fontweight='bold')
    line1 = ax1.plot(period_names, display_times, color=color1, marker='o', 
                     linewidth=3, markersize=8, label=f'Avg Review Time ({time_unit})')
    ax1.tick_params(axis='y', labelcolor=color1)
    ax1.grid(True, alpha=0.3)
    
    # Create second y-axis for comments
    ax2 = ax1.twinx()
    color2 = '#ea4335'  # Google red
    ax2.set_ylabel('Comments per PR', color=color2, fontsize=12, fontweight='bold')
    line2 = ax2.plot(period_names, avg_comments, color=color2, marker='s', 
                     linewidth=3, markersize=8, label='Comments per PR')
    ax2.tick_params(axis='y', labelcolor=color2)
    
    # Rotate x-axis labels for better readability
    plt.setp(ax1.get_xticklabels(), rotation=45, ha='right')
    
    # Add title and legend
    plt.title('PR Review Metrics Over Time\nDual-Axis View: Review Time vs Comments', 
              fontsize=16, fontweight='bold', pad=20)
    
    # Combine legends from both axes
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper left', 
               bbox_to_anchor=(0.02, 0.98), framealpha=0.9)
    
    # Add PR count annotations
    for i, (period, count, time, comments) in enumerate(zip(period_names, pr_counts, display_times, avg_comments)):
        if count > 0:  # Only annotate periods with data
            # Add small text showing PR count
            ax1.annotate(f'{count} PRs', 
                        xy=(i, time), 
                        xytext=(5, 10), 
                        textcoords='offset points',
                        fontsize=8, 
                        alpha=0.7,
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='white', alpha=0.7))
    
    plt.tight_layout()
    plt.savefig('review_metrics_overview.png', dpi=300, bbox_inches='tight')
    plt.close()

def create_distribution_charts(all_time_deltas, all_comment_counts):
    """Create distribution histograms"""
    
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6))
    
    # Review time distribution
    if all_time_deltas:
        # Convert to days for better readability if needed
        max_time = max(all_time_deltas)
        if max_time > 100:
            time_data = [t/24 for t in all_time_deltas]
            time_unit = "days"
        else:
            time_data = all_time_deltas
            time_unit = "hours"
        
        ax1.hist(time_data, bins=20, color='#4285f4', alpha=0.7, edgecolor='black')
        ax1.set_xlabel(f'Review Time ({time_unit})')
        ax1.set_ylabel('Number of PRs')
        ax1.set_title('Review Time Distribution')
        ax1.grid(True, alpha=0.3)
        
        # Add statistics
        mean_time = statistics.mean(time_data)
        median_time = statistics.median(time_data)
        ax1.axvline(mean_time, color='red', linestyle='--', linewidth=2, label=f'Mean: {mean_time:.1f}')
        ax1.axvline(median_time, color='orange', linestyle='--', linewidth=2, label=f'Median: {median_time:.1f}')
        ax1.legend()
    
    # Comment count distribution
    if all_comment_counts:
        ax2.hist(all_comment_counts, bins=range(max(all_comment_counts)+2), 
                color='#ea4335', alpha=0.7, edgecolor='black')
        ax2.set_xlabel('Comments per PR')
        ax2.set_ylabel('Number of PRs')
        ax2.set_title('Comments per PR Distribution')
        ax2.grid(True, alpha=0.3)
        
        # Add statistics
        mean_comments = statistics.mean(all_comment_counts)
        median_comments = statistics.median(all_comment_counts)
        ax2.axvline(mean_comments, color='red', linestyle='--', linewidth=2, label=f'Mean: {mean_comments:.1f}')
        ax2.axvline(median_comments, color='orange', linestyle='--', linewidth=2, label=f'Median: {median_comments:.1f}')
        ax2.legend()
    
    plt.tight_layout()
    plt.savefig('review_time_distribution.png', dpi=300, bbox_inches='tight')
    plt.close()
    
    # Create separate comment distribution chart
    fig, ax = plt.subplots(figsize=(10, 6))
    if all_comment_counts:
        ax.hist(all_comment_counts, bins=range(max(all_comment_counts)+2), 
                color='#ea4335', alpha=0.7, edgecolor='black')
        ax.set_xlabel('Comments per PR')
        ax.set_ylabel('Number of PRs')
        ax.set_title('Comments per PR Distribution')
        ax.grid(True, alpha=0.3)
        
        mean_comments = statistics.mean(all_comment_counts)
        median_comments = statistics.median(all_comment_counts)
        ax.axvline(mean_comments, color='red', linestyle='--', linewidth=2, label=f'Mean: {mean_comments:.1f}')
        ax.axvline(median_comments, color='orange', linestyle='--', linewidth=2, label=f'Median: {median_comments:.1f}')
        ax.legend()
    
    plt.tight_layout()
    plt.savefig('comment_distribution.png', dpi=300, bbox_inches='tight')
    plt.close()

def create_trend_analysis_chart(sorted_periods, periods_data):
    """Create detailed trend analysis with moving averages"""
    
    if len(sorted_periods) < 3:
        return  # Need at least 3 periods for trend analysis
    
    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(16, 12))
    
    period_names = [format_period_name(period) for period in sorted_periods]
    
    # 1. Review time trends with moving average
    avg_times = []
    for period in sorted_periods:
        times = periods_data[period]['time_deltas']
        avg_times.append(statistics.mean(times) if times else 0)
    
    # Convert to days if needed
    max_time = max(avg_times) if avg_times else 0
    if max_time > 100:
        display_times = [t/24 for t in avg_times]
        time_unit = "days"
    else:
        display_times = avg_times
        time_unit = "hours"
    
    ax1.plot(period_names, display_times, 'o-', color='#4285f4', linewidth=2, markersize=6)
    
    # Add moving average if we have enough data points
    if len(display_times) >= 3:
        moving_avg = []
        for i in range(len(display_times)):
            start_idx = max(0, i-1)
            end_idx = min(len(display_times), i+2)
            moving_avg.append(statistics.mean(display_times[start_idx:end_idx]))
        ax1.plot(period_names, moving_avg, '--', color='red', linewidth=2, alpha=0.7, label='3-period moving avg')
        ax1.legend()
    
    ax1.set_title(f'Review Time Trend ({time_unit})')
    ax1.set_ylabel(f'Avg Review Time ({time_unit})')
    plt.setp(ax1.get_xticklabels(), rotation=45, ha='right')
    ax1.grid(True, alpha=0.3)
    
    # 2. Comment trends
    avg_comments = []
    for period in sorted_periods:
        comments = periods_data[period]['comment_counts']
        avg_comments.append(statistics.mean(comments) if comments else 0)
    
    ax2.plot(period_names, avg_comments, 's-', color='#ea4335', linewidth=2, markersize=6)
    ax2.set_title('Comments per PR Trend')
    ax2.set_ylabel('Avg Comments per PR')
    plt.setp(ax2.get_xticklabels(), rotation=45, ha='right')
    ax2.grid(True, alpha=0.3)
    
    # 3. PR Volume
    pr_counts = []
    for period in sorted_periods:
        pr_counts.append(len(periods_data[period]['time_deltas']))
    
    ax3.bar(period_names, pr_counts, color='#34a853', alpha=0.7)
    ax3.set_title('PR Volume per Period')
    ax3.set_ylabel('Number of PRs')
    plt.setp(ax3.get_xticklabels(), rotation=45, ha='right')
    ax3.grid(True, alpha=0.3)
    
    # 4. Review efficiency (PRs per day / avg review time)
    efficiency = []
    for i, period in enumerate(sorted_periods):
        if avg_times[i] > 0:
            # Efficiency = PRs processed / average review time
            eff = pr_counts[i] / (avg_times[i] / 24)  # Normalize to daily efficiency
            efficiency.append(eff)
        else:
            efficiency.append(0)
    
    ax4.plot(period_names, efficiency, '^-', color='#ff9800', linewidth=2, markersize=6)
    ax4.set_title('Review Efficiency\n(PRs processed per day / avg review time)')
    ax4.set_ylabel('Efficiency Score')
    plt.setp(ax4.get_xticklabels(), rotation=45, ha='right')
    ax4.grid(True, alpha=0.3)
    
    plt.suptitle('Detailed Trend Analysis', fontsize=16, fontweight='bold')
    plt.tight_layout()
    plt.savefig('trend_analysis.png', dpi=300, bbox_inches='tight')
    plt.close()

def is_within_date_range(date):
    """Check if a date falls within the specified range"""
    if START_DATE:
        start_date = datetime.strptime(START_DATE, "%Y-%m-%d").replace(tzinfo=date.tzinfo)
        if date < start_date:
            return False

    if END_DATE:
        end_date = datetime.strptime(END_DATE, "%Y-%m-%d").replace(tzinfo=date.tzinfo)
        if date > end_date:
            return False

    return True

def get_period_key(date, grouping):
    """Generate a period key based on the grouping method"""
    if grouping == "monthly":
        return f"{date.year}-{date.month:02d}"
    elif grouping == "semi-monthly":
        if date.day <= 15:
            return f"{date.year}-{date.month:02d}-H1"  # First half
        else:
            return f"{date.year}-{date.month:02d}-H2"  # Second half
    else:
        raise ValueError("Grouping must be 'monthly' or 'semi-monthly'")

def format_period_name(period_key):
    """Convert period key to readable format"""
    if "-H1" in period_key or "-H2" in period_key:
        # Semi-monthly format
        parts = period_key.split("-")
        year, month = parts[0], parts[1]
        half = "1st half" if parts[2] == "H1" else "2nd half"
        month_name = datetime(int(year), int(month), 1).strftime("%B")
        return f"{month_name} {year} ({half})"
    else:
        # Monthly format
        year, month = period_key.split("-")
        month_name = datetime(int(year), int(month), 1).strftime("%B")
        return f"{month_name} {year}"

def calculate_statistics(time_deltas, comment_counts):
    """Calculate mean, min, max for time deltas and comment counts"""
    if not time_deltas:
        return None

    stats = {
        'count': len(time_deltas),
        'time': {
            'mean': statistics.mean(time_deltas),
            'min': min(time_deltas),
            'max': max(time_deltas)
        }
    }

    if comment_counts:
        stats['comments'] = {
            'mean': statistics.mean(comment_counts),
            'min': min(comment_counts),
            'max': max(comment_counts)
        }

    return stats

def main():
    prs = get_prs()

    # Group PRs by period - store time deltas, comment counts, and detailed comment data
    periods = defaultdict(lambda: {'time_deltas': [], 'comment_counts': [], 'comment_details': []})
    filtered_out_count = 0
    all_comment_categories = defaultdict(int)

    print("Analyzing PR comments for issue categorization...")
    
    for i, pr in enumerate(prs):
        pr_number = pr["number"]
        created_at = parser.parse(pr["created_at"])

        # Check if PR is within date range
        if not is_within_date_range(created_at):
            filtered_out_count += 1
            continue

        first_review_time = get_first_review_time(pr_number)

        if first_review_time:
            # Calculate review time
            delta = (first_review_time - created_at).total_seconds() / 3600  # hours

            # Get comment count
            comment_count = get_pr_comments_count(pr_number)
            
            # Get detailed comment data for categorization (sample every 10th PR to avoid too many API calls)
            comment_details = []
            if i % 10 == 0:  # Sample every 10th PR
                comment_details = get_pr_comment_details(pr_number)
                for comment in comment_details:
                    category = categorize_comment(comment['body'])
                    all_comment_categories[category] += 1

            # Store data
            period_key = get_period_key(created_at, GROUPING)
            periods[period_key]['time_deltas'].append(delta)
            periods[period_key]['comment_counts'].append(comment_count)
            periods[period_key]['comment_details'].extend(comment_details)

    # Generate structured report
    generate_structured_report(periods, filtered_out_count, all_comment_categories)

def generate_structured_report(periods, filtered_out_count, comment_categories):
    """Generate structured report in the requested format"""
    
    # Calculate overall statistics
    all_time_deltas = []
    all_comment_counts = []
    total_prs = 0
    
    for period_data in periods.values():
        all_time_deltas.extend(period_data['time_deltas'])
        all_comment_counts.extend(period_data['comment_counts'])
        total_prs += len(period_data['time_deltas'])
    
    # Display filtering info
    date_range_info = []
    if START_DATE:
        date_range_info.append(f"from {START_DATE}")
    if END_DATE:
        date_range_info.append(f"to {END_DATE}")
    filter_text = " ".join(date_range_info) if date_range_info else "all dates"
    
    print(f"\n{'='*80}")
    print(f"PULL REQUEST REVIEW METRICS REPORT")
    print(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Repository: {OWNER}/{REPO}")
    print(f"Analysis Period: {filter_text}")
    print(f"{'='*80}")
    
    # Tool/Platform section
    print(f"\n📊 TOOL/PLATFORM: GitHub with built-in API")
    print(f"   Repository: https://github.com/{OWNER}/{REPO}")
    print(f"   Team Size: 3 members (2 devs + 1 QA)")
    
    # Core Metrics section
    print(f"\n📈 CORE METRICS:")
    if all_time_deltas:
        avg_review_time = statistics.mean(all_time_deltas)
        min_review_time = min(all_time_deltas)
        max_review_time = max(all_time_deltas)
        
        print(f"   • Avg Review Time: {avg_review_time:.1f} hours ({avg_review_time/24:.1f} days)")
        print(f"     └ Time from PR creation to first review comment")
        print(f"     └ Min: {min_review_time:.1f}h, Max: {max_review_time:.1f}h")
    
    if all_comment_counts:
        avg_comments = statistics.mean(all_comment_counts)
        min_comments = min(all_comment_counts)
        max_comments = max(all_comment_counts)
        
        print(f"   • Comments per PR: Mean = {avg_comments:.1f}, Min = {min_comments}, Max = {max_comments}")
        print(f"     └ Total PRs analyzed: {total_prs}")
        print(f"     └ PRs with reviews: {len([x for x in all_comment_counts if x > 0])}")
    
    # Issue Types section
    print(f"\n🔍 ISSUE TYPES (from comment analysis):")
    if comment_categories:
        total_categorized = sum(comment_categories.values())
        if total_categorized > 0:
            for category, count in sorted(comment_categories.items(), key=lambda x: x[1], reverse=True):
                percentage = (count / total_categorized) * 100
                print(f"   • {category.title()}: {percentage:.0f}% ({count} comments)")
        else:
            print("   • Limited comment data available for categorization")
            print("   • Recommend enabling more detailed comment analysis")
    else:
        print("   • No comment categorization data available")
        print("   • Increase sampling rate for detailed analysis")
    
    # Observations section
    observations = analyze_review_patterns(periods)
    print(f"\n🔎 OBSERVATIONS:")
    if observations:
        for i, obs in enumerate(observations, 1):
            print(f"   {i}. {obs}")
    else:
        print("   • No significant patterns detected in current dataset")
    
    # Add specific observations for small teams
    if all_time_deltas:
        avg_time = statistics.mean(all_time_deltas)
        if avg_time > 72:
            print(f"   • With only 3 team members, review bottlenecks are likely due to limited reviewer availability")
        if len(all_time_deltas) > 1:
            time_variance = statistics.stdev(all_time_deltas)
            if time_variance > avg_time:
                print(f"   • High time variance suggests need for more structured review assignment process")
    
    # Recent trends
    sorted_periods = sorted(periods.keys())
    if len(sorted_periods) >= 3:
        recent_periods = sorted_periods[-3:]
        recent_times = []
        for period in recent_periods:
            if periods[period]['time_deltas']:
                recent_times.extend(periods[period]['time_deltas'])
        
        if recent_times:
            recent_avg = statistics.mean(recent_times)
            overall_avg = statistics.mean(all_time_deltas)
            if recent_avg < overall_avg * 0.8:
                print(f"   • Positive trend: Recent 3 months show {((overall_avg - recent_avg)/overall_avg)*100:.0f}% improvement in review times")
            elif recent_avg > overall_avg * 1.2:
                print(f"   • Concerning trend: Recent 3 months show {((recent_avg - overall_avg)/overall_avg)*100:.0f}% slower review times")
    
    # Action Taken section
    print(f"\n✅ ACTION TAKEN:")
    print(f"   • Generated comprehensive metrics analysis for {total_prs} PRs")
    print(f"   • Identified key performance indicators and patterns")
    print(f"   • [PLACEHOLDER] Add your recent actions here:")
    print(f"     └ e.g., 'Introduced pre-commit hooks for linting'")
    print(f"     └ e.g., 'Set up Slack notifications for PR reviews'")
    
    # Next Steps section  
    print(f"\n🎯 NEXT STEPS:")
    if all_time_deltas:
        avg_time = statistics.mean(all_time_deltas)
        if avg_time > 48:
            print(f"   • Set 24-hour review SLA for small team efficiency")
            print(f"   • Implement round-robin review assignment")
        
        if statistics.mean(all_comment_counts) < 1:
            print(f"   • Encourage more detailed code review feedback")
            print(f"   • Create review checklist for consistent quality")
    
    print(f"   • Schedule weekly review metrics discussion in team standup")
    print(f"   • Consider pair review sessions for complex PRs")
    print(f"   • [PLACEHOLDER] Add your planned actions here")
    
    # Additional Comments section
    print(f"\n💬 ADDITIONAL COMMENTS:")
    print(f"   • Small team context: 3 members may create review bottlenecks")
    print(f"   • Filtered out {filtered_out_count} PRs outside date range")
    print(f"   • Consider implementing automated pre-review checks to reduce manual review load")
    print(f"   • Data collection period: {filter_text}")
    
    # Summary table
    print(f"\n📋 SUMMARY TABLE:")
    print(f"   ┌─────────────────────────────┬──────────────┐")
    print(f"   │ Metric                      │ Value        │")
    print(f"   ├─────────────────────────────┼──────────────┤")
    if all_time_deltas:
        print(f"   │ Avg Review Time             │ {statistics.mean(all_time_deltas):.1f} hours   │")
        print(f"   │ Median Review Time          │ {statistics.median(all_time_deltas):.1f} hours   │")
    if all_comment_counts:
        print(f"   │ Avg Comments per PR         │ {statistics.mean(all_comment_counts):.1f}        │")
    print(f"   │ Total PRs Analyzed          │ {total_prs}          │")
    print(f"   │ Team Size                   │ 3 members    │")
    print(f"   └─────────────────────────────┴──────────────┘")
    
    print(f"\n{'='*80}")
    print("Report complete. Use this data for team retrospectives and process improvement.")
    
    # Generate visualizations
    print(f"\n🎨 Generating visualizations...")
    try:
        create_visualizations(periods, all_time_deltas, all_comment_counts)
    except Exception as e:
        print(f"   ⚠️  Error generating charts: {e}")
        print(f"   💡 Install matplotlib with: pip install matplotlib")
        print(f"   📊 Text report above is still available for analysis")

if __name__ == "__main__":
    main()
